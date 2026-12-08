"""Doubles de test d'assistant-service : dépôt en mémoire (mêmes méthodes que Repository), passerelle simulée, fournisseurs scriptés. Aucun réseau, aucun modèle."""
import itertools
import json
import time
import uuid
from datetime import datetime, timedelta, timezone

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from app.services import proposals as P
from app.exceptions import Conflict, NotFound

ISS, AUD = "http://localhost:18080/realms/reloop", "reloop-api"
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)


def make_token(roles, sub="u1", username="tester"):
    now = int(time.time())
    return jwt.encode({"iss": ISS, "aud": AUD, "sub": sub, "exp": now + 300, "typ": "Bearer", "roles": roles, "preferred_username": username}, KEY, algorithm="RS256", headers={"kid": "k"})


class MemoryRepo:
    """Même contrat que Repository, en mémoire : propriété par owner, idempotence des actions, journal des appels."""

    def __init__(self):
        self.conversations, self.msgs, self.tasks, self.tool_log, self.actions, self.provider_events, self.proposals = {}, {}, {}, [], {}, [], {}
        self._n = itertools.count(1)

    async def create_conversation(self, owner, title, audience="staff"):
        cid = str(uuid.uuid4())
        self.conversations[cid] = {"id": cid, "owner_sub": owner, "title": title, "audience": audience}
        self.msgs[cid] = []
        return cid

    async def get_conversation(self, owner, cid, audience=None):
        c = self.conversations.get(cid)
        return c if c and c["owner_sub"] == owner and (audience is None or c.get("audience", "staff") == audience) else None

    async def list_conversations(self, owner, limit=30, audience=None):
        return [c for c in self.conversations.values() if c["owner_sub"] == owner and (audience is None or c.get("audience", "staff") == audience)]

    async def delete_conversation(self, owner, cid, audience=None):
        if await self.get_conversation(owner, cid, audience) is None:
            return False
        self.conversations.pop(cid), self.msgs.pop(cid)
        return True

    async def add_message(self, cid, role, content, provider=None, model=None, task_id=None):
        self.msgs[cid].append({"role": role, "content": content, "provider": provider, "model": model, "task_id": task_id})

    async def messages(self, cid, limit=None):
        m = self.msgs[cid]
        return m[-limit:] if limit else list(m)

    async def claim_submission(self, owner, audience, key, request_hash):
        store = self.__dict__.setdefault("submissions", {})
        if (owner, audience, key) in store:
            return store[(owner, audience, key)]
        store[(owner, audience, key)] = {"request_hash": request_hash, "task_id": None, "conversation_id": None}
        return None

    async def complete_submission(self, owner, audience, key, task_id, conversation_id):
        self.submissions[(owner, audience, key)].update(task_id=task_id, conversation_id=conversation_id)

    async def release_submission(self, owner, audience, key):
        if self.submissions.get((owner, audience, key), {}).get("task_id") is None:
            self.submissions.pop((owner, audience, key), None)

    async def create_task(self, cid, owner, audience="staff", correlation_id=None):
        tid = str(uuid.uuid4())
        self.tasks[tid] = {"id": tid, "conversation_id": cid, "owner_sub": owner, "state": "queued", "steps": [], "result": None, "error": None, "audience": audience}
        return tid

    async def get_task(self, owner, tid, audience=None):
        t = self.tasks.get(tid)
        return dict(t) if t and t["owner_sub"] == owner and (audience is None or t.get("audience", "staff") == audience) else None

    async def running_task(self, cid):
        return next((t["id"] for t in self.tasks.values() if t["conversation_id"] == cid and t["state"] in ("queued", "running")), None)

    async def set_task(self, tid, state=None, result=None, error=None):
        t = self.tasks[tid]
        if t["state"] in ("done", "failed", "cancelled", "interrupted"):
            return
        t["state"] = state or t["state"]
        t["result"] = result if result is not None else t["result"]
        t["error"] = error or t["error"]

    async def add_step(self, tid, step):
        self.tasks[tid]["steps"].append(step)
        return self.tasks[tid]["state"]

    async def heartbeat(self, task_ids):
        return [t for t in task_ids if self.tasks[t]["state"] == "cancelled"]

    async def fail_stale_tasks(self, stale_seconds):
        return 0

    async def interrupt_tasks(self, task_ids):
        busy = [t for t in task_ids if self.tasks[t]["state"] in ("queued", "running")]
        for t in busy:
            self.tasks[t]["state"] = "interrupted"
        return len(busy)

    async def log_tool_call(self, tid, cid, name, args, status, source, summary, duration_ms):
        self.tool_log.append({"task": tid, "name": name, "args": args, "status": status, "summary": summary})

    async def log_provider_event(self, cid, tid, frm, to, cause):
        self.provider_events.append((frm, to, cause))

    async def create_ui_action(self, cid, tid, owner, type_, route_id, params, key, ttl_seconds):
        for a in self.actions.values():
            if a["conversation_id"] == cid and a["idempotency_key"] == key:
                return {**a, "created": False}
        aid = str(uuid.uuid4())
        row = {"action_id": aid, "conversation_id": cid, "task_id": tid, "owner_sub": owner, "type": type_, "route_id": route_id, "params": params, "state": "authorized", "idempotency_key": key,
               "expires_at": (datetime.now(timezone.utc) + timedelta(seconds=ttl_seconds)).isoformat(), "ack_detail": None}
        self.actions[aid] = row
        return {**row, "created": True}

    async def get_ui_action(self, owner, aid):
        a = self.actions.get(aid)
        return a if a and a["owner_sub"] == owner else None

    async def ack_ui_action(self, owner, aid, state, detail):
        a = await self.get_ui_action(owner, aid)
        if a is None:
            raise NotFound()
        if a["state"] not in ("authorized", "sent"):
            raise Conflict("ACTION_NOT_PENDING", f"action déjà {a['state']}")
        a["state"], a["ack_detail"] = state, detail
        return a

    async def actions_for_task(self, tid):
        return [a for a in self.actions.values() if a["task_id"] == tid]

    async def create_proposal(self, owner, content, plan, creation_key, ttl_hours, task_id):
        for p in self.proposals.values():
            if p["creation_key"] == creation_key:
                return {**p, "created": False}
        pid = str(uuid.uuid4())
        row = {"id": pid, "created_by": owner, "status": "DRAFT", "version": 1, "content": content, "content_hash": P.content_hash(content), "creation_key": creation_key,
               "expires_at": (datetime.now(timezone.utc) + timedelta(hours=ttl_hours)).isoformat()}
        self.proposals[pid] = row
        return {**row, "created": True}

    async def get_proposal(self, pid):
        return self.proposals.get(pid)

    async def proposals_for_demand(self, demand_id, limit=40):
        out = []
        for p in self.proposals.values():
            c = p["content"]
            seen = {d for l in c.get("lines", []) for d in l.get("demands", [])} | {x["demand_id"] for x in c.get("coverage", [])} | {x["demand_id"] for x in c.get("already_covered", [])}
            if demand_id in seen:
                out.append({"id": p["id"], "status": p["status"], "content": c})
        return out

    # rapports -------------------------------------------------------------------------------------------------------------------
    async def save_report(self, owner, report, files, trigger="user", correlation_id=None):
        key = (owner, report["kind"], trigger, report["period"]["start"], report["period"]["end"], json.dumps(report["filters"], sort_keys=True))
        store = self.__dict__.setdefault("reports", {})
        created = key not in store
        rid = store[key]["id"] if not created else str(uuid.uuid4())
        view = {**report, "id": rid, "trigger": trigger, "correlation_id": correlation_id, "created": created,
                "files": [{"format": k, "sha256": v["sha256"], "verified": v["verified"], "verification": v["verification"], "size": len(v["content"])} for k, v in files.items()]}
        store[key] = {"id": rid, "owner": owner, "view": view, "files": files}
        return view

    def _can_see(self, r, owner, shared):
        return r["owner"] == owner or (shared and r["view"].get("trigger") in ("schedule", "event"))

    async def get_report(self, owner, rid, shared=False):
        return next((r["view"] for r in self.__dict__.get("reports", {}).values() if r["id"] == rid and self._can_see(r, owner, shared)), None)

    async def list_reports(self, owner, limit=30, shared=False):
        return [{"id": r["id"], "kind": r["view"]["kind"], "title": r["view"]["title"]} for r in self.__dict__.get("reports", {}).values() if self._can_see(r, owner, shared)]

    async def get_report_file(self, owner, rid, fmt, shared=False):
        r = next((r for r in self.__dict__.get("reports", {}).values() if r["id"] == rid and self._can_see(r, owner, shared)), None)
        f = r["files"].get(fmt) if r else None
        return {"format": fmt, "content": f["content"], "sha256": f["sha256"]} if f and f["verified"] else None

    # réceptions ----------------------------------------------------------------------------------------------------------------
    def _rc(self):
        return self.__dict__.setdefault("rc", {"policy": {"auto_apply_enabled": False, "allowed_roles": ["admin"], "allowed_warehouses": [], "allowed_formats": ["json", "csv"], "max_lines": 200,
                                                           "max_quantity_per_line": 50, "max_total_quantity": 500}, "batches": {}, "lines": {}, "clock": 0.0})

    async def get_receipt_policy(self):
        return dict(self._rc()["policy"])

    async def set_receipt_policy(self, actor, p):
        self._rc()["policy"] = {**p, "updated_by": actor}
        return dict(self._rc()["policy"])

    async def create_receipt_batch(self, owner, receipt_ref, fmt, name, sha, correlation_id):
        for b in self._rc()["batches"].values():
            if b["receipt_ref"] == receipt_ref:
                if b["source_sha256"] != sha:
                    raise Conflict("RECEIPT_REF_REUSED", "référence déjà utilisée avec un contenu différent")
                return dict(b), False
        b = {"id": str(uuid.uuid4()), "receipt_ref": receipt_ref, "owner_sub": owner, "source_format": fmt, "source_name": name, "source_sha256": sha, "state": "extracted", "mode": "review", "correlation_id": correlation_id}
        self._rc()["batches"][b["id"]] = b
        return dict(b), True

    async def add_receipt_lines(self, batch_id, lines):
        for l in lines:
            if any(x["batch_id"] == batch_id and x["line_ref"] == l["line_ref"] for x in self._rc()["lines"].values()):
                continue
            row = {"id": str(uuid.uuid4()), "batch_id": batch_id, "line_no": l["line_no"], "line_ref": l["line_ref"], "raw": l["raw"], "normalized": None, "status": "extracted", "reason": None,
                   "idempotency_key": l["idempotency_key"], "effect": None, "applied_by": None, "applied_at": None, "attempts": 0, "last_attempt_at": None}
            self._rc()["lines"][row["id"]] = row

    async def get_receipt(self, batch_id):
        b = self._rc()["batches"].get(batch_id)
        return dict(b) if b else None

    async def receipt_lines(self, batch_id):
        return [dict(l) for l in sorted(self._rc()["lines"].values(), key=lambda x: x["line_no"]) if l["batch_id"] == batch_id]

    async def get_receipt_line(self, line_id):
        l = self._rc()["lines"].get(line_id)
        return dict(l) if l else None

    async def list_receipts(self, limit=30):
        return [dict(b) for b in self._rc()["batches"].values()]

    async def set_line_validation(self, line_id, status, reason, normalized):
        l = self._rc()["lines"][line_id]
        if l["status"] in ("applying", "applied"):
            return False
        l.update(status=status, reason=reason, normalized=normalized)
        return True

    async def claim_receipt_line(self, line_id, actor):
        rc = self._rc()
        l = rc["lines"][line_id]
        stale = l["status"] == "applying" and rc["clock"] - (l["last_attempt_at"] or 0) > 60
        if l["status"] in ("valid", "failed") or stale:
            l.update(status="applying", attempts=l["attempts"] + 1, last_attempt_at=rc["clock"], applied_by=actor)
            return dict(l)
        return None

    async def finish_receipt_line(self, line_id, status, reason, effect, applied_by):
        l = self._rc()["lines"][line_id]
        l.update(status=status, reason=reason, effect=effect)
        if applied_by:
            l["applied_by"] = applied_by
        return dict(l)

    async def claim_resume(self, owner, tid, audience):
        t = self.tasks.get(tid)
        if t and t["owner_sub"] == owner and t.get("audience", "staff") == audience and t["state"] == "interrupted":
            t.update(state="queued", error=None, resume_count=t.get("resume_count", 0) + 1)
            return {"id": tid, "conversation_id": t["conversation_id"], "resume_count": t["resume_count"]}
        return None

    async def executed_writes(self, conversation_id):
        tasks = {t for t, v in self.tasks.items() if v["conversation_id"] == conversation_id}
        return [{"name": e["name"], "summary": "ok"} for e in self.tool_log if e["task"] in tasks and e["status"] == "ok" and e["name"] in ("prepare_purchase_proposal", "generate_report", "receipt_import")]

    async def get_preferences(self, owner, audience):
        return dict(self.__dict__.setdefault("prefs", {}).get((owner, audience), {}))

    async def set_preference(self, owner, audience, key, value):
        self.__dict__.setdefault("prefs", {}).setdefault((owner, audience), {})[key] = value

    async def delete_preference(self, owner, audience, key):
        d = self.__dict__.setdefault("prefs", {}).get((owner, audience), {})
        n = 1 if key in d else (len(d) if key is None else 0)
        d.pop(key, None) if key else d.clear()
        return n

    async def log_provider_call(self, rec):
        self.__dict__.setdefault("provider_calls", []).append(rec)

    async def record_task_usage(self, tid, steps, tokens_in, tokens_out, limits):
        self.tasks[tid].update(step_count=steps, tokens_in=tokens_in, tokens_out=tokens_out, limits=limits)

    # automatisations ------------------------------------------------------------------------------------------------------------
    async def start_automation_run(self, automation, window_key, initiator):
        runs = self.__dict__.setdefault("runs", {})
        clock = self._rc()["clock"]
        cur = runs.get((automation, window_key))
        if cur is None:
            runs[(automation, window_key)] = cur = {"id": str(uuid.uuid4()), "automation": automation, "window_key": window_key, "state": "running", "detail": {"attempts": 1, "initiator": initiator}, "started_at": clock}
            return dict(cur)
        attempts = cur["detail"].get("attempts", 1)
        retry = (cur["state"] in ("failed", "partial") and clock - cur["started_at"] > 600) or (cur["state"] == "running" and clock - cur["started_at"] > 1800)
        if attempts < 3 and retry:
            cur.update(state="running", started_at=clock, detail={"attempts": attempts + 1, "initiator": initiator})
            return dict(cur)
        return None

    async def finish_automation_run(self, run_id, state, detail):
        for r in self.__dict__.get("runs", {}).values():
            if r["id"] == run_id:
                r["state"] = state
                r["detail"] = {**r["detail"], **detail}

    async def list_automation_runs(self, limit=30):
        return [dict(r) for r in self.__dict__.get("runs", {}).values()]

    async def set_line_raw(self, line_id, raw):
        l = self._rc()["lines"][line_id]
        if l["status"] not in ("applying", "applied"):
            l["raw"] = raw

    async def set_batch_state(self, batch_id, state, mode=None, policy_snapshot=None):
        b = self._rc()["batches"][batch_id]
        b["state"] = state
        if mode:
            b["mode"] = mode
        if policy_snapshot is not None:
            b["policy_snapshot"] = policy_snapshot


class FakeGateway:
    """Passerelle simulée : enregistre les appels (méthode, chemin, paramètres, jeton) et renvoie des réponses scriptées par chemin."""

    def __init__(self, responses=None):
        self.responses, self.calls = responses or {}, []

    async def request(self, method, path, token, *, params=None, json_body=None):
        self.calls.append({"method": method, "path": path, "params": params, "token": token})
        r = self.responses.get(path)
        if isinstance(r, Exception):
            raise r
        if r is None:
            raise AssertionError(f"appel inattendu : {method} {path}")
        return r(params) if callable(r) else r


@pytest.fixture()
def repo():
    return MemoryRepo()

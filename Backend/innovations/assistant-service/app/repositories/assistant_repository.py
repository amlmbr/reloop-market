"""Persistance PostgreSQL (schéma assistant, rôle assistant_svc) : conversations, tâches, appels d'outils, REGISTRE des actions d'interface, basculements, brouillons d'achat.

Toutes les lectures sont limitées au propriétaire (`owner_sub` du jeton validé) : une conversation, une tâche ou une action d'un autre utilisateur est introuvable (404, jamais 403).
Les changements d'état des brouillons sont des UPDATE conditionnels dans la même transaction que l'événement d'historique (append-only) : pas de double transition en concurrence.
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import AsyncConnectionPool

from ..exceptions import Conflict, NotFound
from ..services import proposals as P


def _iso(v: Any) -> Any:
    return v.astimezone(timezone.utc).isoformat() if isinstance(v, datetime) else v


def _row(r: dict | None) -> dict | None:
    if r is None:
        return None
    return {k: (_iso(v) if isinstance(v, datetime) else str(v) if isinstance(v, uuid.UUID) else v) for k, v in r.items()}


class Repository:
    def __init__(self, pool: AsyncConnectionPool):
        self.pool = pool

    async def _one(self, sql: str, params=()) -> dict | None:
        async with self.pool.connection() as c, c.cursor(row_factory=dict_row) as cur:
            await cur.execute(sql, params)
            return await cur.fetchone()

    async def _all(self, sql: str, params=()) -> list[dict]:
        async with self.pool.connection() as c, c.cursor(row_factory=dict_row) as cur:
            await cur.execute(sql, params)
            return await cur.fetchall()

    # ---- conversations ---------------------------------------------------------------------------------------------------------
    async def ping(self) -> None:
        await self._one("SELECT 1 AS ok")

    async def create_conversation(self, owner: str, title: str | None, audience: str = "staff") -> str:
        r = await self._one("INSERT INTO conversations (owner_sub, title, audience) VALUES (%s, %s, %s) RETURNING id", (owner, (title or "")[:200] or None, audience))
        return str(r["id"])

    async def get_conversation(self, owner: str, cid: str, audience: str | None = None) -> dict | None:
        """Propriétaire ET public : une conversation du personnel est introuvable depuis l'assistant client, et inversement, même avec la même identité."""
        return _row(await self._one("SELECT * FROM conversations WHERE id = %s AND owner_sub = %s AND (%s::text IS NULL OR audience = %s)", (cid, owner, audience, audience)))

    async def list_conversations(self, owner: str, limit: int = 30, audience: str | None = None) -> list[dict]:
        return [_row(r) for r in await self._all("SELECT id, title, created_at, updated_at FROM conversations WHERE owner_sub = %s AND (%s::text IS NULL OR audience = %s) ORDER BY updated_at DESC LIMIT %s",
                                                 (owner, audience, audience, limit))]

    async def delete_conversation(self, owner: str, cid: str, audience: str | None = None) -> bool:
        r = await self._one("DELETE FROM conversations WHERE id = %s AND owner_sub = %s AND (%s::text IS NULL OR audience = %s) RETURNING id", (cid, owner, audience, audience))
        return r is not None

    async def purge_older_than(self, days: int) -> int:
        async with self.pool.connection() as c, c.cursor() as cur:
            await cur.execute("DELETE FROM conversations WHERE updated_at < now() - make_interval(days => %s)", (days,))
            return cur.rowcount or 0

    async def add_message(self, cid: str, role: str, content: str, provider: str | None = None, model: str | None = None, task_id: str | None = None) -> None:
        async with self.pool.connection() as c, c.transaction():
            await c.execute("INSERT INTO messages (conversation_id, role, content, provider, model, task_id) VALUES (%s,%s,%s,%s,%s,%s)", (cid, role, content[:20000], provider, model, task_id))
            await c.execute("UPDATE conversations SET updated_at = now() WHERE id = %s", (cid,))

    async def messages(self, cid: str, limit: int | None = None) -> list[dict]:
        rows = await self._all("SELECT role, content, provider, model, created_at, task_id FROM messages WHERE conversation_id = %s ORDER BY id", (cid,))
        rows = rows[-limit:] if limit else rows
        return [_row(r) for r in rows]

    # ---- tâches ------------------------------------------------------------------------------------------------------------------
    # ---- idempotence du chat -----------------------------------------------------------------------------------------------------
    async def claim_submission(self, owner: str, audience: str, key: str, request_hash: str) -> dict | None:
        """Réserve la clé AVANT tout effet. None : à nous de traiter ; sinon la prise en charge existante (empreinte, tâche, conversation)."""
        async with self.pool.connection() as c, c.cursor(row_factory=dict_row) as cur:
            await cur.execute("DELETE FROM chat_submissions WHERE expires_at < now()")   # clés valables 24 h
            await cur.execute("INSERT INTO chat_submissions (owner_sub, audience, idem_key, request_hash) VALUES (%s,%s,%s,%s) ON CONFLICT DO NOTHING",
                              (owner, audience, key, request_hash))
            if cur.rowcount == 1:
                return None
            await cur.execute("SELECT request_hash, task_id::text AS task_id, conversation_id::text AS conversation_id FROM chat_submissions "
                              "WHERE owner_sub = %s AND audience = %s AND idem_key = %s", (owner, audience, key))
            return await cur.fetchone()

    async def complete_submission(self, owner: str, audience: str, key: str, task_id: str, conversation_id: str) -> None:
        async with self.pool.connection() as c:
            await c.execute("UPDATE chat_submissions SET task_id = %s, conversation_id = %s WHERE owner_sub = %s AND audience = %s AND idem_key = %s",
                            (task_id, conversation_id, owner, audience, key))

    async def release_submission(self, owner: str, audience: str, key: str) -> None:
        """Échec avant la création de la tâche : la même demande doit pouvoir être renvoyée."""
        async with self.pool.connection() as c:
            await c.execute("DELETE FROM chat_submissions WHERE owner_sub = %s AND audience = %s AND idem_key = %s AND task_id IS NULL", (owner, audience, key))

    async def create_task(self, cid: str, owner: str, audience: str = "staff", correlation_id: str | None = None) -> str:
        r = await self._one("INSERT INTO tasks (conversation_id, owner_sub, audience, correlation_id) VALUES (%s,%s,%s,%s) RETURNING id", (cid, owner, audience, correlation_id))
        return str(r["id"])

    async def get_task(self, owner: str, tid: str, audience: str | None = None) -> dict | None:
        return _row(await self._one("SELECT * FROM tasks WHERE id = %s AND owner_sub = %s AND (%s::text IS NULL OR audience = %s)", (tid, owner, audience, audience)))

    async def running_task(self, cid: str) -> str | None:
        r = await self._one("SELECT id FROM tasks WHERE conversation_id = %s AND state IN ('queued','running','awaiting_approval') LIMIT 1", (cid,))
        return str(r["id"]) if r else None

    async def set_task(self, tid: str, state: str | None = None, result: dict | None = None, error: str | None = None) -> None:
        async with self.pool.connection() as c:
            await c.execute("UPDATE tasks SET state = coalesce(%s, state), result = coalesce(%s, result), error = coalesce(%s, error) WHERE id = %s AND state NOT IN ('done','partial','failed','cancelled','interrupted')",
                            (state, Jsonb(result) if result is not None else None, error, tid))

    async def add_step(self, tid: str, step: dict) -> str | None:
        """Renvoie l'état courant de la tâche : une annulation reçue par une autre instance est vue avant l'étape suivante."""
        r = await self._one("UPDATE tasks SET steps = steps || %s::jsonb, step_count = step_count + 1 WHERE id = %s RETURNING state", (json.dumps([step], ensure_ascii=False), tid))
        return r["state"] if r else None

    async def heartbeat(self, task_ids: list[str]) -> list[str]:
        """Signe de vie des tâches exécutées ICI (le déclencheur met `updated_at` à jour) ; renvoie celles qui ont été annulées ailleurs."""
        if not task_ids:
            return []
        rows = await self._all("UPDATE tasks SET state = state WHERE id = ANY(%s::uuid[]) RETURNING id, state", (task_ids,))
        return [str(r["id"]) for r in rows if r["state"] == "cancelled"]

    async def _interrupt(self, condition: str, param) -> int:
        async with self.pool.connection() as c, c.cursor() as cur:
            await cur.execute("UPDATE tasks SET state = 'interrupted', error = 'service redémarré pendant l''exécution' WHERE state IN ('queued','running') AND " + condition, (param,))
            return cur.rowcount or 0

    async def fail_stale_tasks(self, stale_seconds: float) -> int:
        """Une tâche « en cours » sans signe de vie (instance tuée) est marquée INTERROMPUE ; celles d'une autre instance vivante ne sont pas
        touchées. Reprise explicite possible : aucune écriture n'est rejouée automatiquement."""
        return await self._interrupt("updated_at < now() - make_interval(secs => %s)", stale_seconds)

    async def interrupt_tasks(self, task_ids: list[str]) -> int:
        """Arrêt normal d'une instance : ses tâches sont rendues reprenables tout de suite."""
        return await self._interrupt("id = ANY(%s::uuid[])", task_ids) if task_ids else 0

    async def claim_resume(self, owner: str, tid: str, audience: str) -> dict | None:
        """Réserve la REPRISE d'une tâche interrompue (UPDATE conditionnel) : même identifiant de tâche, donc mêmes clés d'idempotence pour toute écriture déjà tentée."""
        return _row(await self._one("UPDATE tasks SET state = 'queued', error = NULL, resume_count = resume_count + 1 WHERE id = %s AND owner_sub = %s AND audience = %s AND state = 'interrupted' RETURNING id, conversation_id, resume_count",
                                    (tid, owner, audience)))

    async def log_tool_call(self, tid: str, cid: str, name: str, args: dict, status: str, source: dict | None, summary: str | None, duration_ms: int) -> None:
        async with self.pool.connection() as c:
            await c.execute("INSERT INTO tool_calls (task_id, conversation_id, name, args, status, source, result_summary, duration_ms) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
                            (tid, cid, name, Jsonb(args), status, Jsonb(source) if source else None, (summary or "")[:2000] or None, duration_ms))

    async def log_provider_event(self, cid: str | None, tid: str | None, frm: str | None, to: str, cause: str) -> None:
        async with self.pool.connection() as c:
            await c.execute("INSERT INTO provider_events (conversation_id, task_id, from_provider, to_provider, cause) VALUES (%s,%s,%s,%s,%s)", (cid, tid, frm, to, cause))

    # ---- actions d'interface (registre) ------------------------------------------------------------------------------------
    async def create_ui_action(self, cid: str, tid: str | None, owner: str, type_: str, route_id: str, params: dict, key: str, ttl_seconds: int) -> dict:
        """Idempotent : la même intention (clé) dans la même conversation renvoie l'action EXISTANTE (après un rejeu ou une bascule de fournisseur)."""
        exp = datetime.now(timezone.utc) + timedelta(seconds=ttl_seconds)
        async with self.pool.connection() as c, c.cursor(row_factory=dict_row) as cur:
            await cur.execute("INSERT INTO ui_actions (conversation_id, task_id, owner_sub, type, route_id, params, idempotency_key, expires_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s) "
                              "ON CONFLICT (conversation_id, idempotency_key) DO NOTHING RETURNING *", (cid, tid, owner, type_, route_id, Jsonb(params), key, exp))
            row = await cur.fetchone()
            created = row is not None
            if not created:
                await cur.execute("SELECT * FROM ui_actions WHERE conversation_id = %s AND idempotency_key = %s", (cid, key))
                row = await cur.fetchone()
        out = _row(row)
        out["created"] = created
        return out

    async def get_ui_action(self, owner: str, action_id: str) -> dict | None:
        return _row(await self._one("SELECT * FROM ui_actions WHERE action_id = %s AND owner_sub = %s", (action_id, owner)))

    async def ack_ui_action(self, owner: str, action_id: str, state: str, detail: str | None) -> dict:
        row = await self._one("UPDATE ui_actions SET state = %s, acked_at = now(), ack_detail = %s WHERE action_id = %s AND owner_sub = %s AND state IN ('authorized','sent') AND expires_at > now() RETURNING *",
                              (state, (detail or "")[:500] or None, action_id, owner))
        if row is None:
            cur = await self.get_ui_action(owner, action_id)
            if cur is None:
                raise NotFound()
            raise Conflict("ACTION_NOT_PENDING", f"action déjà {cur['state']} ou expirée")
        return _row(row)

    async def actions_for_task(self, tid: str) -> list[dict]:
        return [_row(r) for r in await self._all("SELECT action_id, type, route_id, params, state, expires_at, ack_detail FROM ui_actions WHERE task_id = %s ORDER BY created_at", (tid,))]

    # ---- brouillons d'achat (A9) --------------------------------------------------------------------------------------------
    async def _event(self, cur, pid, event_type, frm, to, actor, detail=None) -> None:
        await cur.execute("INSERT INTO proposal_events (proposal_id, event_type, from_status, to_status, actor, detail) VALUES (%s,%s,%s,%s,%s,%s)",
                          (pid, event_type, frm, to, actor, Jsonb(detail or {})))

    async def create_proposal(self, owner: str, content: dict, plan: dict, creation_key: str, ttl_hours: int, task_id: str | None) -> dict:
        h = P.content_hash(content)
        exp = datetime.now(timezone.utc) + timedelta(hours=ttl_hours)
        async with self.pool.connection() as c, c.transaction(), c.cursor(row_factory=dict_row) as cur:
            await cur.execute("INSERT INTO purchase_proposals (created_by, budget_cents, plan, content_hash, expires_at, creation_key, source_task_id) VALUES (%s,%s,%s,%s,%s,%s,%s) "
                              "ON CONFLICT (creation_key) DO NOTHING RETURNING *", (owner, content["budget_cents"], Jsonb({"content": content, "plan": plan}), h, exp, creation_key, task_id))
            row = await cur.fetchone()
            created = row is not None
            if created:
                await self._event(cur, row["id"], "created", None, "DRAFT", owner, {"hash": h, "version": 1})
            else:
                await cur.execute("SELECT * FROM purchase_proposals WHERE creation_key = %s", (creation_key,))
                row = await cur.fetchone()
        out = self._proposal_view(row)
        out["created"] = created
        return out

    @staticmethod
    def _proposal_view(r: dict) -> dict:
        v = _row(r)
        v["content"] = (v.pop("plan") or {}).get("content")
        return v

    async def _expire_if_needed(self, row: dict | None) -> dict | None:
        if row and row["status"] in ("DRAFT", "PENDING_APPROVAL", "APPROVED") and row["expires_at"] <= datetime.now(timezone.utc):
            async with self.pool.connection() as c, c.transaction(), c.cursor(row_factory=dict_row) as cur:
                await cur.execute("UPDATE purchase_proposals SET status = 'EXPIRED' WHERE id = %s AND status IN ('DRAFT','PENDING_APPROVAL','APPROVED') RETURNING *", (row["id"],))
                new = await cur.fetchone()
                if new:
                    await self._event(cur, row["id"], "expired", row["status"], "EXPIRED", "système")
                    return new
            return await self._one("SELECT * FROM purchase_proposals WHERE id = %s", (row["id"],))
        return row

    async def get_proposal(self, pid: str) -> dict | None:
        row = await self._expire_if_needed(await self._one("SELECT * FROM purchase_proposals WHERE id = %s", (pid,)))
        return self._proposal_view(row) if row else None

    async def list_proposals(self, limit: int = 20) -> list[dict]:
        out = []
        for r in await self._all("SELECT * FROM purchase_proposals ORDER BY created_at DESC LIMIT %s", (limit,)):
            r = await self._expire_if_needed(r)
            v = self._proposal_view(r)
            v.pop("content", None)
            out.append(v)
        return out

    async def proposals_for_demand(self, demand_id: str, limit: int = 40) -> list[dict]:
        """Brouillons récents (non expirés ou non) dont le contenu mentionne ce dossier (ligne d'achat ou pièces déjà couvertes) : lecture seule, jamais d'écriture."""
        out = []
        for r in await self._all("SELECT * FROM purchase_proposals ORDER BY created_at DESC LIMIT %s", (limit,)):
            r = await self._expire_if_needed(r)
            v = self._proposal_view(r)
            c = v.get("content") or {}
            seen = {d for l in c.get("lines", []) for d in l.get("demands", [])} | {x["demand_id"] for x in c.get("coverage", [])} | {x["demand_id"] for x in c.get("already_covered", [])}
            if demand_id in seen:
                out.append({"id": v["id"], "status": v["status"], "content": c})
        return out

    async def proposal_events(self, pid: str) -> list[dict]:
        return [_row(r) for r in await self._all("SELECT event_type, from_status, to_status, actor, detail, occurred_at FROM proposal_events WHERE proposal_id = %s ORDER BY id", (pid,))]

    async def transition(self, pid: str, actor: str, event: str, to: str, *, expect: tuple[str, ...], sets: str = "", params: tuple = (), detail: dict | None = None,
                         where_extra: str = "", where_params: tuple = ()) -> dict:
        """UPDATE conditionnel (état attendu + garde-fous) + événement, atomiques. Lève Conflict si la condition n'est plus vraie (concurrence, rejeu, modification)."""
        async with self.pool.connection() as c, c.transaction(), c.cursor(row_factory=dict_row) as cur:
            await cur.execute(f"UPDATE purchase_proposals SET status = %s{(', ' + sets) if sets else ''} WHERE id = %s AND status = ANY(%s) AND expires_at > now() {where_extra} RETURNING *",
                              (to, *params, pid, list(expect), *where_params))
            row = await cur.fetchone()
            if row is None:
                await cur.execute("SELECT status, expires_at FROM purchase_proposals WHERE id = %s", (pid,))
                cur_row = await cur.fetchone()
                if cur_row is None:
                    raise NotFound()
                if cur_row["expires_at"] <= datetime.now(timezone.utc) and cur_row["status"] not in P.TERMINAL:
                    raise Conflict("PROPOSAL_EXPIRED", "le brouillon a expiré")
                raise Conflict("INVALID_STATE", f"transition impossible depuis « {cur_row['status']} » (ou contenu modifié depuis)")
            await self._event(cur, pid, event, expect[0] if len(expect) == 1 else None, to, actor, detail)
        return self._proposal_view(row)

    async def edit_proposal(self, pid: str, actor: str, content: dict) -> dict:
        """Modification du contenu : version +1, nouvelle empreinte, approbation EFFACÉE, retour à DRAFT."""
        h = P.content_hash(content)
        async with self.pool.connection() as c, c.transaction(), c.cursor(row_factory=dict_row) as cur:
            await cur.execute("SELECT * FROM purchase_proposals WHERE id = %s FOR UPDATE", (pid,))
            cur_row = await cur.fetchone()
            if cur_row is None:
                raise NotFound()
            if cur_row["status"] not in ("DRAFT", "PENDING_APPROVAL", "APPROVED"):
                raise Conflict("INVALID_STATE", f"un brouillon « {cur_row['status']} » ne se modifie plus")
            if cur_row["expires_at"] <= datetime.now(timezone.utc):
                raise Conflict("PROPOSAL_EXPIRED", "le brouillon a expiré")
            plan = cur_row["plan"]
            plan["content"] = content
            await cur.execute("UPDATE purchase_proposals SET status = 'DRAFT', version = version + 1, content_hash = %s, budget_cents = %s, plan = %s, approved_by = NULL, approved_at = NULL, "
                              "approved_version = NULL, approved_hash = NULL WHERE id = %s RETURNING *", (h, content["budget_cents"], Jsonb(plan), pid))
            row = await cur.fetchone()
            await self._event(cur, pid, "edited", cur_row["status"], "DRAFT", actor, {"version": row["version"], "hash": h, "approval_invalidated": cur_row["status"] != "DRAFT"})
        return self._proposal_view(row)

    async def execute_proposal(self, pid: str, actor: str, key: str) -> tuple[dict, bool]:
        """Exécution SIMULÉE, idempotente : la même clé renvoie le même résultat ; une autre clé sur un brouillon déjà exécuté est refusée (aucun deuxième engagement)."""
        async with self.pool.connection() as c, c.transaction(), c.cursor(row_factory=dict_row) as cur:
            await cur.execute("SELECT * FROM purchase_proposals WHERE id = %s FOR UPDATE", (pid,))
            row = await cur.fetchone()
            if row is None:
                raise NotFound()
            if row["status"] == "COMPLETED":
                if row["execution_key"] == key:
                    return self._proposal_view(row), False
                raise Conflict("ALREADY_EXECUTED", "ce brouillon a déjà été exécuté : aucun deuxième engagement n'est créé")
            if row["status"] != "APPROVED":
                raise Conflict("INVALID_STATE", f"exécution impossible depuis « {row['status']} »")
            if row["expires_at"] <= datetime.now(timezone.utc):
                raise Conflict("PROPOSAL_EXPIRED", "le brouillon a expiré")
            if row["approved_hash"] != row["content_hash"] or row["approved_version"] != row["version"]:
                raise Conflict("APPROVAL_STALE", "l'approbation ne correspond plus au contenu courant")
            ref = "SIM-" + uuid.uuid4().hex[:10].upper()
            await self._event(cur, pid, "executing", "APPROVED", "EXECUTING", actor, {"key": key})
            await cur.execute("UPDATE purchase_proposals SET status = 'COMPLETED', execution_key = %s, executed_at = now(), execution_ref = %s WHERE id = %s RETURNING *", (key, ref, pid))
            done = await cur.fetchone()
            await self._event(cur, pid, "completed", "EXECUTING", "COMPLETED", actor, {"execution_ref": ref, "supplier": "SIMULATED"})
        return self._proposal_view(done), True

    # ---- rapports (phase 2) -----------------------------------------------------------------------------------------------------
    @staticmethod
    def _report_view(r: dict, files: list[dict]) -> dict:
        c = r["content"]
        return {"id": r["id"], "kind": r["kind"], "trigger": r["trigger"], "title": c.get("title"),
                "period": {"label": c.get("period_label"), "start": r["period_start"], "end": r["period_end"], "timezone": r["timezone"], "end_exclusive": True},
                "filters": r["filters"], "sections": c.get("sections", {}), "sources": r["sources"], "unavailable": r["unavailable"], "complete": c.get("complete"),
                "generated_at": r["generated_at"], "correlation_id": r.get("correlation_id"),
                "files": [{"format": f["format"], "sha256": f["sha256"], "verified": f["verified"], "verification": f["verification"], "size": f["size"]} for f in files]}

    async def save_report(self, owner: str, report: dict, files: dict[str, dict], trigger: str = "user", correlation_id: str | None = None) -> dict:
        """Enregistre le rapport et ses fichiers RELUS dans UNE transaction. Même propriétaire + type + déclencheur + période + filtres = un seul rapport : la régénération le met à jour."""
        content = {"title": report["title"], "period_label": report["period"]["label"], "complete": report["complete"], "sections": report["sections"]}
        async with self.pool.connection() as c, c.cursor(row_factory=dict_row) as cur:
            await cur.execute("INSERT INTO reports (owner_sub, kind, trigger, period_start, period_end, timezone, filters, content, sources, unavailable, correlation_id, generated_at) "
                              "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (owner_sub, kind, trigger, period_start, period_end, filters) DO UPDATE SET "
                              "content = EXCLUDED.content, sources = EXCLUDED.sources, unavailable = EXCLUDED.unavailable, correlation_id = EXCLUDED.correlation_id, generated_at = EXCLUDED.generated_at "
                              "RETURNING *, (xmax = 0) AS created",
                              (owner, report["kind"], trigger, report["period"]["start"], report["period"]["end"], report["period"]["timezone"], Jsonb(report["filters"]), Jsonb(content),
                               Jsonb(report["sources"]), Jsonb(report["unavailable"]), correlation_id, report["generated_at"]))
            row = await cur.fetchone()
            # Pas de DELETE accordé au rôle de service sur les fichiers : on remplace par UPSERT, et un format non régénéré est marqué non vérifié (jamais servi).
            await cur.execute("UPDATE report_files SET verified = FALSE, verification = 'non régénéré lors de la dernière génération', content = ''::bytea WHERE report_id = %s", (row["id"],))
            for fmt, f in files.items():
                await cur.execute("INSERT INTO report_files (report_id, format, content, sha256, verified, verification) VALUES (%s,%s,%s,%s,%s,%s) "
                                  "ON CONFLICT (report_id, format) DO UPDATE SET content = EXCLUDED.content, sha256 = EXCLUDED.sha256, verified = EXCLUDED.verified, verification = EXCLUDED.verification, created_at = now()",
                                  (row["id"], fmt, f["content"], f["sha256"], f["verified"], f["verification"]))
        created = row.pop("created")
        view = self._report_view(_row(row), [{"format": k, "sha256": v["sha256"], "verified": v["verified"], "verification": v["verification"], "size": len(v["content"])} for k, v in files.items()])
        view["created"] = created
        return view

    async def get_report(self, owner: str, rid: str, shared: bool = False) -> dict | None:
        """`shared` : l'appelant peut aussi lire les rapports d'automatisation (déclencheur schedule/event), réservés aux rôles qui lisent toutes les sources (admin, analyst)."""
        r = _row(await self._one("SELECT * FROM reports WHERE id = %s AND (owner_sub = %s OR (%s AND trigger IN ('schedule','event')))", (rid, owner, shared)))
        if r is None:
            return None
        files = await self._all("SELECT format, sha256, verified, verification, octet_length(content) AS size FROM report_files WHERE report_id = %s ORDER BY format", (rid,))
        return self._report_view(r, files)

    async def list_reports(self, owner: str, limit: int = 30, shared: bool = False) -> list[dict]:
        rows = await self._all("SELECT id, kind, trigger, period_start, period_end, generated_at, content->>'title' AS title, content->>'period_label' AS period_label, "
                               "(content->>'complete')::boolean AS complete, jsonb_array_length(unavailable) AS unavailable_count FROM reports WHERE owner_sub = %s OR (%s AND trigger IN ('schedule','event')) ORDER BY generated_at DESC LIMIT %s", (owner, shared, limit))
        return [_row(r) for r in rows]

    async def get_report_file(self, owner: str, rid: str, fmt: str, shared: bool = False) -> dict | None:
        """Seul un fichier relu (verified) est servi ; le rapport doit appartenir à l'appelant."""
        return await self._one("SELECT f.format, f.content, f.sha256 FROM report_files f JOIN reports r ON r.id = f.report_id WHERE r.id = %s AND (r.owner_sub = %s OR (%s AND r.trigger IN ('schedule','event'))) AND f.format = %s AND f.verified",
                               (rid, owner, shared, fmt))

    # ---- réceptions de stock (phase 2) ----------------------------------------------------------------------------------------------
    async def get_receipt_policy(self) -> dict:
        return _row(await self._one("SELECT auto_apply_enabled, allowed_roles, allowed_warehouses, allowed_formats, max_lines, max_quantity_per_line, max_total_quantity, updated_by, updated_at FROM receipt_policy WHERE id = 1"))

    async def set_receipt_policy(self, actor: str, p: dict) -> dict:
        row = await self._one("UPDATE receipt_policy SET auto_apply_enabled = %s, allowed_roles = %s, allowed_warehouses = %s, allowed_formats = %s, max_lines = %s, max_quantity_per_line = %s, "
                              "max_total_quantity = %s, updated_by = %s, updated_at = now() WHERE id = 1 RETURNING auto_apply_enabled, allowed_roles, allowed_warehouses, allowed_formats, max_lines, "
                              "max_quantity_per_line, max_total_quantity, updated_by, updated_at",
                              (p["auto_apply_enabled"], p["allowed_roles"], p["allowed_warehouses"], p["allowed_formats"], p["max_lines"], p["max_quantity_per_line"], p["max_total_quantity"], actor))
        return _row(row)

    async def create_receipt_batch(self, owner: str, receipt_ref: str, fmt: str, name: str | None, sha: str, correlation_id: str | None) -> tuple[dict, bool]:
        """Un document de réception = un lot. Même référence et même contenu : le lot EXISTANT est renvoyé (rejeu). Même référence, contenu différent : conflit (jamais une réutilisation silencieuse)."""
        row = await self._one("INSERT INTO receipt_batches (receipt_ref, owner_sub, source_format, source_name, source_sha256, correlation_id) VALUES (%s,%s,%s,%s,%s,%s) "
                              "ON CONFLICT (receipt_ref) DO NOTHING RETURNING *", (receipt_ref, owner, fmt, name, sha, correlation_id))
        if row is not None:
            return _row(row), True
        row = await self._one("SELECT * FROM receipt_batches WHERE receipt_ref = %s", (receipt_ref,))
        if row["source_sha256"] != sha:
            raise Conflict("RECEIPT_REF_REUSED", "cette référence de réception existe déjà avec un contenu différent : un document de réception ne s'applique qu'une fois")
        return _row(row), False

    async def add_receipt_lines(self, batch_id: str, lines: list[dict]) -> None:
        async with self.pool.connection() as c, c.cursor() as cur:
            for l in lines:
                await cur.execute("INSERT INTO receipt_lines (batch_id, line_no, line_ref, raw, idempotency_key) VALUES (%s,%s,%s,%s,%s) ON CONFLICT (batch_id, line_ref) DO NOTHING",
                                  (batch_id, l["line_no"], l["line_ref"], Jsonb(l["raw"]), l["idempotency_key"]))

    async def get_receipt(self, batch_id: str) -> dict | None:
        return _row(await self._one("SELECT * FROM receipt_batches WHERE id = %s", (batch_id,)))

    async def receipt_lines(self, batch_id: str) -> list[dict]:
        return [_row(r) for r in await self._all("SELECT * FROM receipt_lines WHERE batch_id = %s ORDER BY line_no", (batch_id,))]

    async def get_receipt_line(self, line_id: str) -> dict | None:
        return _row(await self._one("SELECT * FROM receipt_lines WHERE id = %s", (line_id,)))

    async def list_receipts(self, limit: int = 30) -> list[dict]:
        rows = await self._all("SELECT b.id, b.receipt_ref, b.owner_sub, b.source_format, b.source_name, b.state, b.mode, b.created_at, b.updated_at, count(l.id) AS lines, "
                               "count(*) FILTER (WHERE l.status = 'applied') AS applied, count(*) FILTER (WHERE l.status = 'pending') AS pending, "
                               "count(*) FILTER (WHERE l.status IN ('rejected','duplicate')) AS rejected FROM receipt_batches b LEFT JOIN receipt_lines l ON l.batch_id = b.id "
                               "GROUP BY b.id ORDER BY b.created_at DESC LIMIT %s", (limit,))
        return [_row(r) for r in rows]

    async def set_line_validation(self, line_id: str, status: str, reason: str | None, normalized: dict | None) -> bool:
        """Écrit le résultat d'une validation ; refuse de toucher une ligne déjà écrite dans le stock (en cours ou appliquée)."""
        row = await self._one("UPDATE receipt_lines SET status = %s, reason = %s, normalized = %s WHERE id = %s AND status NOT IN ('applying','applied') RETURNING id",
                              (status, reason, Jsonb(normalized) if normalized is not None else None, line_id))
        return row is not None

    async def claim_receipt_line(self, line_id: str, actor: str) -> dict | None:
        """Réserve la ligne pour UNE exécution (UPDATE conditionnel atomique) : valide, échouée rejouable, ou « en cours » depuis plus de STUCK_SECONDS (reprise après interruption)."""
        row = await self._one("UPDATE receipt_lines SET status = 'applying', attempts = attempts + 1, last_attempt_at = now(), applied_by = %s WHERE id = %s AND "
                              "(status IN ('valid','failed') OR (status = 'applying' AND last_attempt_at < now() - make_interval(secs => %s))) RETURNING *", (actor, line_id, 60))
        return _row(row)

    async def finish_receipt_line(self, line_id: str, status: str, reason: str | None, effect: dict | None, applied_by: str | None) -> dict:
        row = await self._one("UPDATE receipt_lines SET status = %s, reason = %s, effect = %s, applied_by = COALESCE(%s, applied_by), applied_at = CASE WHEN %s = 'applied' THEN now() ELSE applied_at END "
                              "WHERE id = %s RETURNING *", (status, reason, Jsonb(effect) if effect is not None else None, applied_by, status, line_id))
        return _row(row)

    async def set_batch_state(self, batch_id: str, state: str, mode: str | None = None, policy_snapshot: dict | None = None) -> None:
        await self._one("UPDATE receipt_batches SET state = %s, mode = COALESCE(%s, mode), policy_snapshot = COALESCE(%s, policy_snapshot) WHERE id = %s RETURNING id",
                        (state, mode, Jsonb(policy_snapshot) if policy_snapshot is not None else None, batch_id))

    async def set_line_raw(self, line_id: str, raw: dict) -> None:
        await self._one("UPDATE receipt_lines SET raw = %s WHERE id = %s AND status NOT IN ('applying','applied') RETURNING id", (Jsonb(raw), line_id))

    # ---- automatisations (une exécution par fenêtre) ---------------------------------------------------------------------------------
    async def start_automation_run(self, automation: str, window_key: str, initiator: str) -> dict | None:
        """Réserve l'exécution d'une fenêtre. None si elle a déjà été traitée ou est en cours. Une exécution `failed` ou `partial` n'est reprise qu'après 10 minutes et au plus 3 fois ;
        une exécution `running` depuis plus de 30 minutes (processus arrêté) est reprise comme une exécution échouée."""
        row = await self._one(
            "INSERT INTO automation_runs (automation, window_key, state, detail) VALUES (%s,%s,'running',%s) ON CONFLICT (automation, window_key) DO UPDATE SET state = 'running', started_at = now(), finished_at = NULL, "
            "detail = jsonb_build_object('attempts', COALESCE((automation_runs.detail->>'attempts')::int, 1) + 1, 'initiator', %s::text) WHERE "
            "COALESCE((automation_runs.detail->>'attempts')::int, 1) < 3 AND ((automation_runs.state IN ('failed','partial') AND automation_runs.started_at < now() - interval '10 minutes') "
            "OR (automation_runs.state = 'running' AND automation_runs.started_at < now() - interval '30 minutes')) RETURNING *",
            (automation, window_key, Jsonb({"attempts": 1, "initiator": initiator}), initiator))
        return _row(row)

    async def finish_automation_run(self, run_id: str, state: str, detail: dict) -> None:
        await self._one("UPDATE automation_runs SET state = %s, finished_at = now(), detail = COALESCE(detail, '{}'::jsonb) || %s WHERE id = %s RETURNING id", (state, Jsonb(detail), run_id))

    async def list_automation_runs(self, limit: int = 30) -> list[dict]:
        return [_row(r) for r in await self._all("SELECT id, automation, window_key, state, detail, started_at, finished_at FROM automation_runs ORDER BY started_at DESC LIMIT %s", (limit,))]

    # ---- harnais : journal des appels aux modèles, compteurs de tâche ---------------------------------------------------------------
    async def log_provider_call(self, rec: dict) -> None:
        """Une ligne par appel (jamais de contenu de message ni de secret) : fournisseur réel, issue, délai, jetons, jetons servis par le cache du fournisseur."""
        def uid(v):
            try:
                return str(uuid.UUID(str(v))) if v else None
            except ValueError:
                return None
        await self._one("INSERT INTO provider_calls (task_id, conversation_id, correlation_id, purpose, provider, model, attempt, outcome, reason, latency_ms, tokens_in, tokens_out, cached_tokens, truncated) "
                        "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id",
                        (uid(rec.get("task_id")), uid(rec.get("conversation_id")), rec.get("correlation_id"), rec.get("purpose", "chat"), rec["provider"], rec.get("model"), rec.get("attempt", 1),
                         rec["outcome"], rec.get("reason"), rec.get("latency_ms"), rec.get("tokens_in"), rec.get("tokens_out"), rec.get("cached_tokens"), bool(rec.get("truncated"))))

    async def record_task_usage(self, tid: str, steps: int, tokens_in: int, tokens_out: int, limits: dict) -> None:
        await self._one("UPDATE tasks SET step_count = %s, tokens_in = %s, tokens_out = %s, limits = %s WHERE id = %s RETURNING id", (steps, tokens_in, tokens_out, Jsonb(limits), tid))

    async def llm_stats(self, hours: int = 24) -> dict:
        """Synthèse d'observabilité des appels aux modèles sur la période : volumes, issues, délais, jetons, cache fournisseur mesuré, bascules, tâches par état."""
        since = f"{int(hours)} hours"
        rows = await self._all("SELECT provider, outcome, count(*) AS calls, round(avg(latency_ms))::int AS avg_latency_ms, coalesce(max(latency_ms),0) AS max_latency_ms, coalesce(sum(tokens_in),0)::bigint AS tokens_in, "
                               "coalesce(sum(tokens_out),0)::bigint AS tokens_out, coalesce(sum(cached_tokens),0)::bigint AS cached_tokens, count(*) FILTER (WHERE truncated) AS truncated, "
                               "count(*) FILTER (WHERE tokens_in IS NULL AND outcome = 'ok') AS usage_not_reported FROM provider_calls WHERE created_at > now() - %s::interval GROUP BY provider, outcome ORDER BY provider, outcome", (since,))
        tasks = await self._all("SELECT state, audience, count(*) AS n, coalesce(sum(step_count),0)::int AS steps FROM tasks WHERE created_at > now() - %s::interval GROUP BY state, audience ORDER BY state", (since,))
        fo = await self._one("SELECT count(*) AS n FROM provider_events WHERE occurred_at > now() - %s::interval", (since,))
        return {"window_hours": hours, "calls": [dict(r) for r in rows], "tasks": [dict(r) for r in tasks], "failovers": fo["n"] if fo else 0}

    async def executed_writes(self, conversation_id: str) -> list[dict]:
        """Écritures MÉTIER déjà réussies dans cette conversation (brouillon d'achat, rapport, import de réception) : réinjectées dans le contexte après un changement de fournisseur pour ne pas les refaire."""
        rows = await self._all("SELECT name, args, created_at FROM tool_calls WHERE conversation_id = %s AND status = 'ok' AND name IN ('prepare_purchase_proposal','generate_report','receipt_import') ORDER BY id",
                               (conversation_id,))
        return [{"name": r["name"], "summary": ", ".join(f"{k}={v}" for k, v in (r["args"] or {}).items())[:80] or "ok"} for r in rows]

    # ---- préférences EXPLICITES (séparées de l'historique ; supprimables) -----------------------------------------------------------
    async def get_preferences(self, owner: str, audience: str) -> dict[str, str]:
        return {r["key"]: r["value"] for r in await self._all("SELECT key, value FROM user_preferences WHERE owner_sub = %s AND audience = %s ORDER BY key", (owner, audience))}

    async def set_preference(self, owner: str, audience: str, key: str, value: str) -> None:
        await self._one("INSERT INTO user_preferences (owner_sub, audience, key, value) VALUES (%s,%s,%s,%s) ON CONFLICT (owner_sub, audience, key) DO UPDATE SET value = EXCLUDED.value, updated_at = now() RETURNING key",
                        (owner, audience, key, value))

    async def delete_preference(self, owner: str, audience: str, key: str | None) -> int:
        """Supprime une préférence (ou toutes si `key` est None). Renvoie le nombre de lignes supprimées."""
        async with self.pool.connection() as c, c.cursor() as cur:
            if key:
                await cur.execute("DELETE FROM user_preferences WHERE owner_sub = %s AND audience = %s AND key = %s", (owner, audience, key))
            else:
                await cur.execute("DELETE FROM user_preferences WHERE owner_sub = %s AND audience = %s", (owner, audience))
            return cur.rowcount or 0

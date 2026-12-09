"""Recette fonctionnelle A1–A10 : bibliothèque commune (jetons Keycloak réels, appels HTTP journalisés et EXPURGÉS, création de données de test isolées).

Rien ici ne modifie le code applicatif. Toutes les données créées portent une référence unique de passage (`RUN`) : modèles « Machine ACC-<RUN>-<tag> »,
produits `RL-TST-ACC-*`. Aucune purge des données communes (contrairement à `purge_test_data`). Achats, paiements et envois restent simulés.
Les jetons ne sont jamais écrits : seuls le rôle, la méthode, le chemin, le code HTTP et un extrait expurgé de la réponse sont conservés.
"""
from __future__ import annotations

import json
import os
import re
import secrets
import subprocess
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests" / "integration" / "auth"))
sys.path.insert(0, str(ROOT / "Backend" / "data" / "database"))
import kc  # noqa: E402

OUT = ROOT / "docs" / "evidence" / "innovations-acceptance"
RUN = "ACC" + datetime.now().strftime("%m%d%H%M") + secrets.token_hex(2).upper()

BASES = {
    "gateway": f"http://127.0.0.1:{os.environ.get('GATEWAY_PORT', '18081')}",
    "repairs": f"http://127.0.0.1:{os.environ.get('REPAIRS_PORT', '8006')}",
    "inventory": "http://127.0.0.1:8002",
    "orders": "http://127.0.0.1:8001",
    "catalog": "http://127.0.0.1:8004",
    "assistant": f"http://127.0.0.1:{os.environ.get('ASSISTANT_PORT', '8007')}",
    "ollama": "http://127.0.0.1:11434",
}
CATALOG_GQL = "/v1/catalog/graphql"

ROLE_LOGIN = {
    "admin": ("reloop-admin-web", "admin.demo"), "catalog_manager": ("reloop-admin-web", "catalog.demo"), "analyst": ("reloop-admin-web", "analyst.demo"),
    "logistics": ("reloop-admin-web", "logistics.demo"), "sales": ("reloop-admin-web", "sales.demo"),
    "customer": ("reloop-customer-web", "customer.a"), "customer_b": ("reloop-customer-web", "customer.b"),
}


class Tokens:
    """Jetons réels, renouvelés avant péremption (utilisateurs : 15 min ; compte de service : 5 min). Jamais journalisés."""

    def __init__(self) -> None:
        self._pw = kc.seed_password()
        self._cache: dict[str, tuple[float, str]] = {}

    def get(self, role: str) -> str:
        ttl = 200 if role == "service_account" else 600
        hit = self._cache.get(role)
        if hit and time.time() - hit[0] < ttl:
            return hit[1]
        tok = kc.service_token()["access_token"] if role == "service_account" else kc.login(*ROLE_LOGIN[role][:1], ROLE_LOGIN[role][1], self._pw).access_token
        self._cache[role] = (time.time(), tok)
        return tok

    def sub(self, role: str) -> str:
        import base64
        p = self.get(role).split(".")[1]
        return json.loads(base64.urlsafe_b64decode(p + "=" * (-len(p) % 4)))["sub"]

    def roles_claim(self, role: str) -> list[str]:
        import base64
        p = self.get(role).split(".")[1]
        c = json.loads(base64.urlsafe_b64decode(p + "=" * (-len(p) % 4)))
        return sorted(c.get("realm_access", {}).get("roles", []))


T = Tokens()
_SECRET_KEYS = re.compile(r"token|secret|password|authorization|api[_-]?key", re.I)


def scrub(o: Any, depth: int = 0, limit: int = 8) -> Any:
    """Expurge récursivement (clés sensibles) et borne la taille : listes à 8 éléments, chaînes à 500 caractères."""
    if isinstance(o, dict):
        return {k: ("«expurgé»" if _SECRET_KEYS.search(k) else scrub(v, depth + 1, limit)) for k, v in o.items()}
    if isinstance(o, (set, frozenset, tuple)):
        o = sorted(o, key=str) if isinstance(o, (set, frozenset)) else list(o)
    if isinstance(o, list):
        head = [scrub(v, depth + 1, limit) for v in o[:limit]]
        return head + ([f"…(+{len(o) - limit} éléments)"] if len(o) > limit else [])
    if isinstance(o, str):
        return o if len(o) <= 500 else o[:500] + "…"
    return o


REGISTRY: list["Evidence"] = []


class Evidence:
    """Preuves d'une innovation : appels HTTP (rôle, méthode, chemin, code, extrait expurgé), contrôles (attendu / observé / ok), notes."""

    def __init__(self, ident: str, title: str) -> None:
        self.id, self.title = ident, title
        self.calls: list[dict] = []
        self.checks: list[dict] = []
        self.notes: list[str] = []
        self.data: dict[str, Any] = {}
        self.started = datetime.now(timezone.utc).isoformat(timespec="seconds")
        REGISTRY.append(self)

    def call(self, label: str, role: str | None, method: str, base: str, path: str, *, json_body: Any = None, params: dict | None = None,
             key: str | None = None, timeout: float = 90, extra_headers: dict | None = None) -> httpx.Response:
        headers = dict(extra_headers or {})
        if role:
            headers["Authorization"] = f"Bearer {T.get(role)}"
        if key:
            headers["Idempotency-Key"] = key
        t0 = time.time()
        r = httpx.request(method, BASES[base] + path, json=json_body, params=params, headers=headers, timeout=timeout)
        try:
            body: Any = r.json()
        except Exception:  # noqa: BLE001
            body = r.text[:300]
        self.calls.append({"label": label, "role": role or "anonyme", "method": method, "target": f"{base}:{path}", "params": params, "status": r.status_code,
                           "ms": round((time.time() - t0) * 1000), "request": scrub(json_body) if json_body is not None else None,
                           "idempotency_key_sent": bool(key), "replay_header": r.headers.get("Idempotent-Replay"), "retry_after": r.headers.get("Retry-After"),
                           "response": scrub(body)})
        return r

    def check(self, label: str, expected: Any, observed: Any, ok: bool | None = None) -> bool:
        good = (expected == observed) if ok is None else ok
        self.checks.append({"label": label, "expected": scrub(expected), "observed": scrub(observed), "ok": bool(good)})
        return bool(good)

    def note(self, text: str) -> None:
        self.notes.append(text)

    def save(self) -> dict:
        OUT.mkdir(parents=True, exist_ok=True)
        ok = sum(1 for c in self.checks if c["ok"])
        doc = {"id": self.id, "title": self.title, "run": RUN, "started_at": self.started, "finished_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
               "checks_ok": ok, "checks_total": len(self.checks), "checks": self.checks, "notes": self.notes, "data": scrub(self.data, limit=60), "calls": self.calls}
        (OUT / f"{self.id}.json").write_text(json.dumps(doc, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
        return {"id": self.id, "checks_ok": ok, "checks_total": len(self.checks), "failed": [c["label"] for c in self.checks if not c["ok"]]}


# ---- données de test isolées ------------------------------------------------------------------------------------------------------------
def model(tag: str) -> str:
    return f"Machine {RUN}-{tag}"


def make_product(ev: Evidence, name: str, price: int, models=(), category: str = "PUMP") -> int:
    sku = f"RL-TST-ACC-{uuid.uuid4().hex[:8].upper()}"
    attrs = {"voltage": 230, "flow_rate": 150, "pressure": 15, "dimensions": {"length_mm": 100}}
    if category == "MOTOR":
        attrs |= {"power_w": 300, "rotation_speed_rpm": 3000}
    compat = [{"equipmentModel": m, "validated": v, "source": "constructeur" if v else None} for m, v in models]
    r = ev.call(f"créer le produit « {name} » ({category}, {price} cts)", "catalog_manager", "POST", "catalog", CATALOG_GQL,
                json_body={"query": "mutation($i: CreateProductInput!){ createProduct(input:$i){ productId } }",
                           "variables": {"i": {"sku": sku, "name": f"{name} [{RUN}]", "category": category, "priceCents": price, "attributes": attrs, "compatibility": compat, "publish": True}}})
    body = r.json()
    assert "errors" not in body, body
    return body["data"]["createProduct"]["productId"]


def receive_unit(ev: Evidence, pid: int, wh: int = 3) -> dict:
    r = ev.call(f"réceptionner un exemplaire du produit {pid}", "logistics", "POST", "inventory", "/v1/inventory/units",
                json_body={"product_id": pid, "warehouse_id": wh, "serial_number": f"SN-{RUN}-{uuid.uuid4().hex[:6].upper()}", "origin": "recette"})
    assert r.status_code == 201, r.text
    return r.json()


def quality_check(ev: Evidence, unit_id: str, result: str = "PASS", grade: str = "A", kind: str = "FUNCTIONAL", role: str = "logistics") -> httpx.Response:
    body = {"check_type": kind, "result": result, **({"grade": grade} if result == "PASS" else {})}
    return ev.call(f"contrôle {kind} {result}{' grade ' + grade if result == 'PASS' else ''}", role, "POST", "inventory", f"/v1/inventory/units/{unit_id}/quality-checks", json_body=body)


def certified_unit(ev: Evidence, pid: int, grade: str = "A") -> dict:
    u = receive_unit(ev, pid)
    r = quality_check(ev, u["id"], "PASS", grade)
    assert r.status_code == 201, r.text
    return r.json()


def unit_detail(ev: Evidence, unit_id: str, label: str = "lire l'exemplaire") -> dict:
    return ev.call(label, "service_account", "GET", "inventory", f"/v1/inventory/units/{unit_id}").json()


def stock_line(ev: Evidence, pid: int, wh: int = 3) -> dict | None:
    items = ev.call(f"ligne de stock du produit {pid}", "admin", "GET", "inventory", "/v1/inventory", params={"product_id": pid, "warehouse_id": wh}).json()["items"]
    return items[0] if items else None


TRACKED: list[tuple[str, str]] = []   # (rôle propriétaire, id de dossier) à annuler en fin de recette


def create_repair(ev: Evidence, role: str, mdl: str, symptom: str = "Fuite au niveau de la pompe", key: str | None = None, **extra) -> httpx.Response:
    k = key or f"acc-{RUN}-{uuid.uuid4().hex[:10]}"
    r = ev.call(f"créer un dossier ({role}) pour « {mdl[-14:]} » {extra or ''}".strip(), role, "POST", "repairs", "/v1/repairs",
                json_body={"equipment_model": mdl, "symptom": symptom, **extra}, key=k)
    if r.status_code == 201:
        TRACKED.append((role, r.json()["id"]))
    return r


def get_repair(ev: Evidence, role: str, rid: str, label: str = "lire le dossier", base: str = "repairs") -> httpx.Response:
    return ev.call(label, role, "GET", base, f"/v1/repairs/{rid}")


def accept(ev: Evidence, role: str, rid: str, pid: str, key: str | None = None) -> httpx.Response:
    return ev.call("accepter la proposition (réservation)", role, "POST", "repairs", f"/v1/repairs/{rid}/proposals/{pid}/accept", key=key or f"acc-a-{uuid.uuid4().hex[:10]}")


def wait_until(fn, timeout: float = 120, every: float = 4.0):
    t0 = time.time()
    while time.time() - t0 < timeout:
        v = fn()
        if v:
            return v, round(time.time() - t0, 1)
        time.sleep(every)
    return None, round(time.time() - t0, 1)


def sql(query: str, params=None):
    """Lecture SQL directe (superutilisateur local) : preuve COMPLÉMENTAIRE de persistance ; aucune écriture n'est faite par ce script."""
    from common import pg_superuser
    with pg_superuser() as c:
        c.autocommit = True
        return c.execute(query, params).fetchall()


def kafka_find(topic: str, needle: str, timeout_ms: int = 12000) -> list[dict]:
    """Relit un topic depuis le début (consommateur éphémère, sans groupe) et renvoie les messages dont la valeur contient `needle` : clé, partition, offset, valeur."""
    cmd = ["docker", "compose", "exec", "-T", "kafka", "/opt/kafka/bin/kafka-console-consumer.sh", "--bootstrap-server", "localhost:9092", "--topic", topic,
           "--from-beginning", "--timeout-ms", str(timeout_ms), "--property", "print.key=true", "--property", "print.partition=true", "--property", "print.offset=true",
           "--property", "key.separator=|||"]
    p = subprocess.run(cmd, capture_output=True, text=True, cwd=ROOT, timeout=120)
    out = []
    for line in p.stdout.splitlines():
        if needle in line:
            head, _, val = line.partition("|||")
            out.append({"head": head, "value": val[:700]})
    return out


def cleanup(ev: Evidence) -> dict:
    """Annule les dossiers ouverts créés pendant la recette (l'exemplaire réservé est rendu) pour ne pas polluer les plans d'achats communs. Les produits `RL-TST-ACC-*` restent (purgés par le nettoyage habituel)."""
    done = 0
    for role, rid in TRACKED:
        try:
            r = httpx.post(f"{BASES['repairs']}/v1/repairs/{rid}/cancel", headers={"Authorization": f"Bearer {T.get(role)}"}, json={"reason": "fin de recette"}, timeout=60)
            done += r.status_code == 200
        except Exception:  # noqa: BLE001
            pass
    ev.note(f"nettoyage : {done}/{len(TRACKED)} dossiers de recette annulés")
    return {"cancelled": done, "tracked": len(TRACKED)}

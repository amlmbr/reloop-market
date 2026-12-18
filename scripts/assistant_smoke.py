#!/usr/bin/env python3
"""Essai rapide des deux assistants sur la pile réelle, par la passerelle : une question au client (français puis anglais) et une au personnel. Affiche l'état et le début de la réponse.
Le mot de passe de démonstration est lu dans .env (jamais affiché). Crée quelques conversations de démonstration ; ne modifie ni commande ni stock.

    .venv/Scripts/python scripts/assistant_smoke.py
"""
from __future__ import annotations

import json
import sys
import time
import uuid
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests" / "integration" / "auth"))
import kc  # noqa: E402

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
GATEWAY = "http://localhost:18081"


def ask(token: str, api: str, message: str) -> dict:
    h = {"Authorization": f"Bearer {token}", "Idempotency-Key": uuid.uuid4().hex}
    r = httpx.post(f"{GATEWAY}{api}/chat", json={"message": message}, headers=h, timeout=30)
    if r.status_code != 202:
        return {"state": f"refus HTTP {r.status_code}", "result": {}}
    tid, end = r.json()["task_id"], time.time() + 150
    while time.time() < end:
        t = httpx.get(f"{GATEWAY}{api}/tasks/{tid}", headers={"Authorization": f"Bearer {token}"}, timeout=30).json()
        if t["state"] in ("done", "failed", "cancelled", "partial"):
            return t
        time.sleep(1)
    return {"state": "délai dépassé", "result": {}}


def text_of(task: dict) -> str:
    res = task.get("result") or {}
    for key in ("answer", "text", "message", "content"):
        if isinstance(res.get(key), str) and res[key].strip():
            return res[key].strip()
    return json.dumps(res, ensure_ascii=False)[:400]


def main() -> int:
    pw = kc.seed_password()
    customer = kc.login("reloop-customer-web", "customer.a", pw).access_token
    staff = kc.login("reloop-admin-web", "admin.demo", pw).access_token
    for who, token, api in (("client", customer, "/v1/customer-assistant"), ("personnel", staff, "/v1/assistant")):
        st = httpx.get(f"{GATEWAY}{api}/status", headers={"Authorization": f"Bearer {token}"}, timeout=30)
        print(f"[{who}] état du service : HTTP {st.status_code}")
    cases = [("client", customer, "/v1/customer-assistant", "Comment fonctionne ReLoop ?"),
             ("client", customer, "/v1/customer-assistant", "How does ReLoop work?"),
             ("client", customer, "/v1/customer-assistant", "Ouvre mon panier"),
             ("personnel", staff, "/v1/assistant", "Combien de références sont sous le seuil de stock ?")]
    failures = 0
    for who, token, api, question in cases:
        t = ask(token, api, question)
        ok = t["state"] == "done"
        failures += 0 if ok else 1
        print(f"\n[{who}] « {question} »\n  état : {t['state']} {'OK' if ok else 'ÉCHEC'}\n  réponse : {text_of(t)[:360]}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())

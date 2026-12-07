#!/usr/bin/env python3
"""Pré-contrôle chronométré de la démonstration de soutenance (PRÉPARATION, pas répétition) : vérifie en quelques secondes que tout ce que la démonstration montre est prêt.

    .venv/Scripts/python scripts/demo_precheck.py [--out docs/evidence/validation-20261123/50-precontrole-demonstration.txt]

Vérifie : applications web (8081, 8082), passerelle et services, connexion des 5 comptes de démonstration (Keycloak réel), appels réels sous droits (200 / 403), tableau de bord, alertes,
assistant et modèle local réchauffé, Grafana. Aucun mot de passe affiché (lu dans .env). Code retour 0 si tout est prêt.
Ce script ne remplace PAS une répétition : personne n'a parlé, enchaîné les écrans ni tenu le temps ; il ne prouve que l'état technique.
"""
from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests" / "integration" / "auth"))
import kc  # noqa: E402

GW = "http://127.0.0.1:18081"
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ACCOUNTS = [("admin.demo", "reloop-admin-web", "admin"), ("logistics.demo", "reloop-admin-web", "logistics"), ("analyst.demo", "reloop-admin-web", "analyst"),
            ("sales.demo", "reloop-admin-web", "sales"), ("customer.a", "reloop-customer-web", "customer")]
rows: list[tuple[str, bool, float, str]] = []


def check(name: str, fn) -> object:
    t0 = time.perf_counter()
    try:
        ok, detail, val = fn()
    except Exception as e:  # noqa: BLE001  (on veut toute panne dans le rapport)
        ok, detail, val = False, f"{type(e).__name__}: {str(e)[:100]}", None
    rows.append((name, ok, time.perf_counter() - t0, detail))
    return val


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out")
    a = ap.parse_args()
    pw = kc.seed_password()
    for port in (8081, 8082):
        check(f"application web :{port}", lambda port=port: ((r := httpx.get(f"http://127.0.0.1:{port}/", timeout=10)).status_code == 200, f"HTTP {r.status_code}", None))
    tokens: dict[str, str] = {}
    for user, client, role in ACCOUNTS:
        def login(user=user, client=client, role=role):
            tokens[role] = kc.login(client, user, pw).access_token
            return True, "jeton obtenu", None
        check(f"connexion {user}", login)
    h = lambda role: {"Authorization": f"Bearer {tokens[role]}"}  # noqa: E731
    check("sans jeton : 401", lambda: ((r := httpx.get(f"{GW}/v1/orders", timeout=15)).status_code == 401, f"HTTP {r.status_code}", None))
    check("customer sur le tableau de bord : 403", lambda: ((r := httpx.get(f"{GW}/v1/dashboard/summary", headers=h("customer"), timeout=15)).status_code == 403, f"HTTP {r.status_code}", None))
    check("admin : tableau de bord 200", lambda: ((r := httpx.get(f"{GW}/v1/dashboard/summary", headers=h("admin"), timeout=30)).status_code == 200, f"HTTP {r.status_code}", None))
    check("admin : commandes 200", lambda: ((r := httpx.get(f"{GW}/v1/orders", headers=h("admin"), timeout=30)).status_code == 200, f"HTTP {r.status_code}", None))
    check("admin : alertes 200", lambda: ((r := httpx.get(f"{GW}/v1/alerts", headers=h("admin"), timeout=30)).status_code == 200, f"HTTP {r.status_code}", None))
    check("analyste : commandes en lecture 200", lambda: ((r := httpx.get(f"{GW}/v1/orders", headers=h("analyst"), timeout=30)).status_code == 200, f"HTTP {r.status_code}", None))

    def assistant():
        r = httpx.get(f"{GW}/v1/assistant/status", headers=h("admin"), timeout=30)
        j = r.json()
        return r.status_code == 200 and j.get("local", {}).get("ready") is True, f"état {j.get('state')} ; Azure {j.get('azure', {}).get('state')}", None
    check("assistant : modèle local prêt", assistant)
    check("Ollama : modèle chargé en mémoire (réchauffé)", lambda: ((m := httpx.get("http://127.0.0.1:" + os.environ.get("OLLAMA_PORT", "11434") + "/api/ps", timeout=10).json().get("models", [])) != [], f"{len(m)} modèle(s) chargé(s)", None))
    check("Grafana :13000", lambda: ((r := httpx.get("http://127.0.0.1:13000/api/health", timeout=10)).status_code == 200, f"HTTP {r.status_code}", None))
    check("MinIO console :19001", lambda: ((r := httpx.get("http://127.0.0.1:19001/", timeout=10)).status_code in (200, 307), f"HTTP {r.status_code}", None))
    lines = [f"{'OK ' if ok else 'ÉCHEC'}  {sec:5.2f} s  {name}  ({detail})" for name, ok, sec, detail in rows]
    total = sum(sec for _, _, sec, _ in rows)
    bad = [name for name, ok, _, _ in rows if not ok]
    lines.append(f"\n{len(rows) - len(bad)}/{len(rows)} contrôles réussis en {total:.1f} s" + (f" ; à corriger : {', '.join(bad)}" if bad else " : la démonstration est prête techniquement."))
    text = "\n".join(lines)
    print(text)
    if a.out:
        Path(a.out).write_text(text + "\n", encoding="utf-8")
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())

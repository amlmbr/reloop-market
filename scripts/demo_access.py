#!/usr/bin/env python3
"""Démonstration des droits devant le jury : appelle la passerelle avec des identités réelles (Keycloak) et affiche le code de chaque réponse.

    python scripts/demo_access.py

Montre : sans jeton -> 401 ; mauvais rôle -> 403 ; bon rôle -> 200. Aucun secret affiché (mot de passe lu dans .env). Prérequis : python scripts/up.py.
"""
from __future__ import annotations

import sys
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests" / "integration" / "auth"))
import kc  # noqa: E402  (aide de test : connexion Keycloak réelle)

GW = "http://127.0.0.1:18081"
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

# (libellé, méthode, chemin, rôle ou None, client Keycloak, utilisateur, code attendu)
CASES = [
    ("Sans jeton : liste des commandes", "GET", "/v1/orders", None, None, None, 401),
    ("Jeton falsifié : liste des commandes", "GET", "/v1/orders", "forged", None, None, 401),
    ("Analyste : lire les commandes", "GET", "/v1/orders", "tok", "reloop-admin-web", "analyst.demo", 200),
    ("Analyste : créer une commande", "POST", "/v1/orders", "tok", "reloop-admin-web", "analyst.demo", 403),
    ("Logistique : lire les mouvements de stock", "GET", "/v1/inventory/movements", "tok", "reloop-admin-web", "logistics.demo", 200),
    ("Commercial : lire les mouvements de stock", "GET", "/v1/inventory/movements", "tok", "reloop-admin-web", "sales.demo", 403),
    ("Gestionnaire de catalogue : tableau de bord", "GET", "/v1/dashboard/summary", "tok", "reloop-admin-web", "catalog.demo", 200),
    ("Client : plan d'achats (réservé au personnel)", "GET", "/v1/repairs/recommendations/purchases?budget_cents=100000", "tok", "reloop-customer-web", "customer.a", 403),
    ("Analyste : plan d'achats", "GET", "/v1/repairs/recommendations/purchases?budget_cents=100000", "tok", "reloop-admin-web", "analyst.demo", 200),
]


def main() -> int:
    pw = kc.seed_password()
    tokens: dict[str, str] = {}
    bad = 0
    print(f"{'Appel':<52} {'Obtenu':>7} {'Attendu':>8}")
    for label, method, path, mode, client, user, expected in CASES:
        headers = {}
        if mode == "tok":
            tokens.setdefault(user, kc.login(client, user, pw).access_token)
            headers["Authorization"] = f"Bearer {tokens[user]}"
        elif mode == "forged":
            headers["Authorization"] = "Bearer eyJhbGciOiJub25lIn0.eyJzdWIiOiJ4Iiwicm9sZXMiOlsiYWRtaW4iXX0."
        r = httpx.request(method, GW + path, headers=headers, json={} if method == "POST" else None, timeout=60)
        ok = r.status_code == expected
        bad += not ok
        print(f"{label:<52} {r.status_code:>7} {expected:>8} {'' if ok else '  <-- ÉCART'}")
    print("\n" + ("Tous les codes attendus sont obtenus." if not bad else f"{bad} écart(s)."))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())

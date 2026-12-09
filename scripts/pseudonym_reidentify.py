#!/usr/bin/env python3
"""Ré-identification CONTRÔLÉE d'un code de pseudonymisation (ADR-015) : montre que la pseudonymisation est réversible pour qui détient la clé, et seulement pour lui.

    .venv/Scripts/python scripts/pseudonym_reidentify.py --code cus.k1.<24 hex>        # retrouve l'identifiant client interne (jamais l'adresse e-mail)
    .venv/Scripts/python scripts/pseudonym_reidentify.py --email jeanne@exemple.invalid  # calcule le code d'une adresse connue (pour la chercher dans le lac)

Principe : la clé (PSEUDO_KEY, lue dans l'environnement ou le .env local) recalcule le code de chaque client de `orders.customers` ; le code qui correspond désigne le client.
Sans la bonne clé, aucun code ne correspond : le lac seul ne permet pas de remonter au client. Chaque utilisation devrait être journalisée par l'organisation (non automatisé ici).
Ce n'est pas de l'anonymisation : la donnée reste personnelle tant que la clé et la table des clients existent.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "Backend" / "data" / "streaming"))
sys.path.insert(0, str(ROOT / "Backend" / "data" / "database"))
import pseudonym  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--code")
    g.add_argument("--email")
    a = ap.parse_args()
    from common import pg_superuser  # charge aussi le .env local
    pseudonym.require_key()
    if a.email:
        print(pseudonym.email_code(a.email))
        return 0
    with pg_superuser() as c:
        ids = [r[0] for r in c.execute("SELECT id FROM orders.customers ORDER BY id").fetchall()]
    hits = [i for i in ids if pseudonym.customer_code(i) == a.code]
    if not hits:
        print("aucun client ne correspond à ce code avec la clé fournie")
        return 1
    print(f"client interne n° {hits[0]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

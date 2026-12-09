#!/usr/bin/env python3
"""Résidus de tests : liste ce qui reste dans la pile réelle et, SUR DEMANDE EXPLICITE, retire les anciens résidus sans marque d'exécution.

    python scripts/test_residue.py                 # liste seulement (aucune suppression)
    python scripts/test_residue.py --purge-legacy --yes

Une exécution normale ne supprime JAMAIS les données qu'elle ne possède pas (tests/run_guard.py). Deux familles restent donc à ce script :
- produits `RL-TST-*` d'avant la marque d'exécution (SKU sans `R<6 hex>`) ;
- produits marqués d'une exécution TERMINÉE qui n'a pas pu nettoyer (échec du teardown) : listés, retirés avec --purge-legacy.
La suppression exige le verrou exclusif (aucune exécution de test ne doit tourner) et `--yes`. Aucun secret n'est affiché.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for p in (ROOT / "tests", ROOT / "tests" / "integration" / "auth", ROOT / "tests" / "integration" / "services", ROOT / "Backend" / "data" / "database"):
    sys.path.insert(0, str(p))

import run_guard  # noqa: E402
from common import mongo_client  # noqa: E402

ANY_TEST = "^RL-TST-"
TAGGED = re.compile(r"^RL-TST-(R[0-9A-F]{6})-")


def residue() -> list[tuple[int, str]]:
    m = mongo_client("catalog_owner")
    try:
        return [(d["product_id"], d["sku"]) for d in m["reloop_catalog"].catalog.find({"sku": {"$regex": ANY_TEST}}, {"product_id": 1, "sku": 1}).sort("product_id", 1)]
    finally:
        m.close()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--purge-legacy", action="store_true", help="supprime tous les produits RL-TST-* présents et leurs dépendances (exécution inactive exigée)")
    ap.add_argument("--yes", action="store_true", help="confirmation explicite de la suppression")
    a = ap.parse_args()
    items = residue()
    legacy = [(i, s) for i, s in items if not TAGGED.match(s)]
    print(f"{len(items)} produit(s) de test présent(s) : {len(legacy)} sans marque d'exécution, {len(items) - len(legacy)} marqué(s).")
    for pid, sku in items[:40]:
        print(f"  {pid:>8}  {sku}")
    if not a.purge_legacy:
        return 0
    if not a.yes:
        print("Suppression non faite : ajouter --yes pour confirmer.", file=sys.stderr)
        return 2
    try:
        run = run_guard.acquire("test_residue")
    except run_guard.RunLocked as e:
        print(f"REFUSÉ : {e}", file=sys.stderr)
        return run_guard.EXIT_LOCKED
    try:
        import conftest as services            # tests/integration/services/conftest.py
        services.purge_test_data(residue_pattern=ANY_TEST, since_epoch=True)
        left = residue()
        print(f"Suppression faite. Restant : {len(left)} produit(s) de test.")
        return 0 if not left else 1
    finally:
        run_guard.release(run)


if __name__ == "__main__":
    sys.exit(main())

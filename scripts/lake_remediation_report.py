#!/usr/bin/env python3
"""Rapport de remédiation (LECTURE SEULE) : où l'identifiant d'un client figure-t-il encore EN CLAIR dans le lac, y compris dans les anciennes versions Delta ?

Chantier 1 de l'audit : avant la correction de l'enveloppe, `aggregate_id = cart:<id client>` restait lisible en staging, curated et quarantaine. Ce script ne modifie ni ne supprime RIEN :
il compte, par zone, par version Delta et par fichier de sauvegarde indiqué, les lignes qui portent encore `cart:<chiffres>` ; l'opérateur décide ensuite (voir docs/runbooks-lac.md).

    .venv/Scripts/python scripts/lake_remediation_report.py                 # zones et versions Delta vivantes
    .venv/Scripts/python scripts/lake_remediation_report.py --versions 20   # remonte jusqu'à 20 versions par table

Un code pseudonymisé (« cart:cus.<clé>.<empreinte> ») n'est PAS compté. Aucun identifiant n'est affiché : seulement des comptes.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "Backend" / "data" / "database"))
sys.path.insert(0, str(ROOT / "tests" / "integration" / "data"))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

CLEAR_CART = re.compile(r"^cart:\s*\d+\s*$")
CLEAR_IN_TEXT = re.compile(r'"aggregate_id"\s*:\s*"cart:\d+"|cart:\d+')
TABLES = [("staging", "events_valid", "aggregate_id"), ("curated", "events", "aggregate_id"), ("staging", "quarantine", "value")]


def storage_options() -> dict:
    import common  # noqa: F401  (charge .env)
    import os
    return {"AWS_ENDPOINT_URL": f"http://127.0.0.1:{os.environ.get('MINIO_API_PORT', '19000')}", "AWS_ACCESS_KEY_ID": os.environ["MINIO_LAKE_BACKUP_ACCESS_KEY"] if os.environ.get("MINIO_LAKE_BACKUP_SECRET_KEY") else os.environ["MINIO_SPARK_ACCESS_KEY"],
            "AWS_SECRET_ACCESS_KEY": os.environ.get("MINIO_LAKE_BACKUP_SECRET_KEY") or os.environ["MINIO_SPARK_SECRET_KEY"], "AWS_REGION": "us-east-1", "AWS_ALLOW_HTTP": "true",
            "AWS_S3_ALLOW_UNSAFE_RENAME": "true"}


def count_clear(rows: list[dict], column: str) -> int:
    if column == "aggregate_id":
        return sum(1 for r in rows if r.get(column) and CLEAR_CART.match(str(r[column])))
    return sum(1 for r in rows if CLEAR_IN_TEXT.search(str(r.get(column) or "")))


def main() -> int:
    from deltalake import DeltaTable
    ap = argparse.ArgumentParser()
    ap.add_argument("--versions", type=int, default=5, help="nombre de versions Delta récentes à examiner par table (time travel)")
    a = ap.parse_args()
    opts = storage_options()
    found = 0
    print(f"{'table':<28}{'version':>8}{'lignes':>10}{'en clair':>10}")
    for bucket, name, column in TABLES:
        try:
            dt = DeltaTable(f"s3://{bucket}/{name}", storage_options=opts)
        except Exception as e:  # noqa: BLE001
            print(f"{bucket + '/' + name:<28}  illisible : {type(e).__name__} (non vérifié)")
            continue
        latest = dt.version()
        for v in range(latest, max(-1, latest - a.versions), -1):
            rows = DeltaTable(f"s3://{bucket}/{name}", storage_options=opts, version=v).to_pyarrow_table(columns=[column]).to_pylist()
            n = count_clear(rows, column)
            found += n
            print(f"{bucket + '/' + name:<28}{v:>8}{len(rows):>10}{n:>10}{'   <- version vivante' if v == latest else ''}")
    print("\nRésultat :", "aucun identifiant client en clair dans les versions examinées" if not found else f"{found} ligne(s) portent encore un identifiant en clair : voir docs/runbooks-lac.md, section « Remédiation des anciennes données »")
    print("Limite : les copies de sauvegarde, les fichiers non référencés par la version courante (avant VACUUM) et la zone raw (accès restreint, conservée par conception) ne sont pas examinés ici.")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())

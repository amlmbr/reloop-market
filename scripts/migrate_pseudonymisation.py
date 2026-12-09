#!/usr/bin/env python3
"""Reconstruit les zones staging, curated et consumption AVEC pseudonymisation (ADR-015), à partir de la zone raw conservée.

Pourquoi : avant l'ADR-015, `staging` et `curated` portaient `customer_id` en clair. Une colonne ne se « répare » pas en place dans un lac Delta append-only dont les anciens fichiers
contiennent encore la valeur : on supprime les zones dérivées et leurs points de reprise, puis le pipeline les recalcule depuis `raw` (ce qui démontre aussi que raw suffit à tout reconstruire).

Efface : staging/*, curated/*, consumption/* (et leurs checkpoints), tables analytics dérivées (sales_by_minute, payments_by_minute, stock_levels, alerts) et les compteurs `process`, `windows`, `stock`.
Conserve : raw (copie brute, accès restreint) et son checkpoint, Kafka, les compteurs d'ingestion, toutes les données métier.
Ne touche à AUCUN volume : suppression par `mc rm` dans les seuls espaces listés ci-dessus.

    .venv/Scripts/python scripts/migrate_pseudonymisation.py --yes
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "Backend" / "data" / "database"))
from common import env, pg_connect  # noqa: E402

COMPOSE = ["docker", "compose", "--profile", "core", "--profile", "data"]
PREFIXES = ["staging/events_valid", "staging/quarantine", "staging/_checkpoints", "curated/events", "consumption/sales_by_minute", "consumption/payments_by_minute",
            "consumption/stock_levels", "consumption/alerts", "consumption/orders_by_day", "consumption/_checkpoints"]
DERIVED = ("sales_by_minute", "payments_by_minute", "stock_levels", "alerts")


def run(*args: str, check: bool = True) -> subprocess.CompletedProcess:
    print("$", " ".join(args))
    return subprocess.run(list(args), cwd=ROOT, check=check)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--yes", action="store_true", help="confirme la reconstruction des zones dérivées")
    if not ap.parse_args().yes:
        print(__doc__)
        return 2
    if len(os.environ.get("PSEUDO_KEY") or env("PSEUDO_KEY")) < 24:
        print("PSEUDO_KEY absente du .env : lancez `python scripts/setup.py` (la clé est générée localement, jamais versionnée).")
        return 1
    run(*COMPOSE, "stop", "spark-streaming")
    rm = " ; ".join(f"mc rm --recursive --force local/{p} >/dev/null 2>&1 || true" for p in PREFIXES)
    script = ('mc alias set local http://minio:9000 "$MINIO_ROOT_USER" "$MINIO_ROOT_PASSWORD" >/dev/null && ' + rm + " ; echo zones dérivées supprimées")
    run(*COMPOSE, "run", "--rm", "--no-deps", "--entrypoint", "/bin/sh", "minio-init", "-c", script)
    with pg_connect("analytics_owner") as c:
        c.execute("TRUNCATE " + ", ".join(f"analytics.{t}" for t in DERIVED))
        c.execute("DELETE FROM analytics.pipeline_status WHERE pipeline IN ('process', 'windows', 'stock')")
    run(*COMPOSE, "build", "spark-streaming")
    run(*COMPOSE, "up", "-d", "spark-streaming")
    print("pipeline redémarré : staging, curated et consumption sont recalculés depuis raw ; suivre `docker compose logs -f spark-streaming`.")
    t0 = time.time()
    while time.time() - t0 < 900:
        time.sleep(20)
        out = subprocess.run(COMPOSE + ["logs", "--since", "40s", "spark-streaming"], cwd=ROOT, capture_output=True, text=True).stdout
        if "pseudonymisation active" in out or " lot " in out:
            break
    print("terminé (la cohérence raw = staging + quarantaine se vérifie avec : pytest tests/integration/data -k pseudonym).")
    return 0


if __name__ == "__main__":
    sys.exit(main())

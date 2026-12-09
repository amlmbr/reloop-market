#!/usr/bin/env python3
"""Remet la plateforme de données À ZÉRO pour rejouer une démonstration propre.

Efface : topics Kafka, zones MinIO (raw, staging, curated, consumption) et checkpoints Spark, tables du schéma analytics.
Conserve : toutes les données métier (commandes, stock, paiements, catalogue).
Remet les événements d'outbox en « non publiés » : le relais les republie (jeu de démonstration + événements réels) et le pipeline reconstruit tout.

    python scripts/reset_data_platform.py --yes
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "Backend" / "data" / "database"))
from common import pg_connect, pg_superuser  # noqa: E402

COMPOSE = ["docker", "compose", "--profile", "core", "--profile", "data"]
ANALYTICS = ("sales_by_minute", "payments_by_minute", "stock_levels", "alerts", "pipeline_status", "ingest_offsets")


def run(*args: str) -> None:
    print("$", " ".join(args))
    subprocess.run(list(args), cwd=ROOT, check=True)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--yes", action="store_true", help="confirme l'effacement")
    if not ap.parse_args().yes:
        print(__doc__)
        print("Ajoutez --yes pour confirmer.")
        return 2
    run(*COMPOSE, "stop", "spark-streaming", "outbox-relay")
    run(*COMPOSE, "rm", "-sf", "kafka", "kafka-init", "minio", "minio-init", "spark-streaming")
    subprocess.run(["docker", "volume", "rm", "reloop-market_kafkadata", "reloop-market_miniodata"], cwd=ROOT, check=False)
    with pg_connect("analytics_owner") as c:
        c.execute("TRUNCATE " + ", ".join(f"analytics.{t}" for t in ANALYTICS))
    with pg_superuser() as c:
        for schema in ("orders", "inventory", "payments"):
            c.execute(f"UPDATE {schema}.outbox_events SET published_at = NULL, publish_attempts = 0")
    run(*COMPOSE, "up", "-d")
    print("plateforme de données remise à zéro ; le relais republie l'outbox, le pipeline reconstruit raw -> curated -> analytics.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

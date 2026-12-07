#!/usr/bin/env python3
"""Génère docs/architecture/data-catalog.md à partir des MÉTADONNÉES RÉELLES des tables Delta (schéma, versions, volumes, historique)
et du lignage déclaré ci-dessous. Rien n'est saisi à la main : relancer le script après un changement du pipeline.

    python Backend/data-platform/catalog/gen_catalog.py
Montre aussi le « voyage dans le temps » : lecture de `curated/events` à une version antérieure (option versionAsOf de Delta).
"""
from __future__ import annotations

import os
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]      # racine du dépôt (Backend/data-platform/catalog/)
sys.path.insert(0, str(ROOT / "Backend" / "database"))
import common  # noqa: E402,F401  (charge .env)
import pyarrow as pa  # noqa: E402
from deltalake import DeltaTable  # noqa: E402

OPTS = {"AWS_ENDPOINT_URL": f"http://127.0.0.1:{os.environ.get('MINIO_API_PORT', '19000')}", "AWS_ACCESS_KEY_ID": os.environ["MINIO_SPARK_ACCESS_KEY"],
        "AWS_SECRET_ACCESS_KEY": os.environ["MINIO_SPARK_SECRET_KEY"], "AWS_REGION": "us-east-1", "AWS_ALLOW_HTTP": "true", "AWS_S3_ALLOW_UNSAFE_RENAME": "true"}

TABLES = [  # (zone, table, rôle, alimenté par)
    ("raw", "events", "Copie brute des messages Kafka, jamais modifiée (valeur JSON telle quelle + métadonnées Kafka)", "requête `raw_events` (Kafka)"),
    ("staging", "events_valid", "Événements valides typés, doublons éventuels inclus", "requête `process_events` (raw)"),
    ("staging", "quarantine", "Événements invalides avec la liste des motifs de rejet", "requête `process_events` (raw)"),
    ("curated", "events", "Événements valides dédupliqués par `event_id` : source de vérité analytique", "requête `process_events` (staging)"),
    ("consumption", "sales_by_minute", "Commandes créées par minute (fenêtre + watermark 10 min)", "requête `windows_1m` (curated)"),
    ("consumption", "payments_by_minute", "Paiements acceptés / refusés par minute", "requête `windows_1m` (curated)"),
    ("consumption", "stock_levels", "Stock reconstitué depuis les deltas de mouvements", "requête `stock_levels` (curated)"),
    ("consumption", "alerts", "Alertes (stock bas) et leur état", "requête `stock_levels` (curated)"),
    ("consumption", "orders_by_day", "Agrégat quotidien recalculé (batch de réconciliation)", "job `spark-batch` (curated)"),
]
LINEAGE = """```mermaid
flowchart LR
  subgraph Sources
    O[(orders.outbox_events)] --> R1[outbox-relay]
    I[(inventory.outbox_events)] --> R1
    P[(payments.outbox_events)] --> R1
    G[event-generator<br/>synthétique] --> K
  end
  R1 --> K{{Kafka<br/>reloop.*.events}}
  K -->|raw_events| RAW[raw/events]
  RAW -->|process_events| STG[staging/events_valid]
  RAW -->|process_events| Q[staging/quarantine]
  STG -->|insertion si absent par event_id| CUR[curated/events]
  CUR -->|windows_1m + watermark| SALES[consumption/sales_by_minute]
  CUR -->|windows_1m + watermark| PAY[consumption/payments_by_minute]
  CUR -->|stock_levels| STK[consumption/stock_levels]
  CUR -->|stock_levels| AL[consumption/alerts]
  CUR -->|spark-batch| DAY[consumption/orders_by_day]
  SALES --> PG[(PostgreSQL analytics)]
  PAY --> PG
  STK --> PG
  AL --> PG
  PG --> INS[insights-service] --> GW[api-gateway] --> ADM[Frontend/apps/admin]
```"""


def human(n: int) -> str:
    for unit in ("o", "Ko", "Mo", "Go"):
        if n < 1024:
            return f"{n:.0f} {unit}" if unit == "o" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} To"


def main() -> int:
    out = [
        "# Catalogue de données (généré)",
        "",
        f"> Généré le {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')} par `Backend/data-platform/catalog/gen_catalog.py` à partir des **métadonnées réelles** des tables Delta (MinIO). "
        "Ne pas éditer à la main : relancer le script.",
        "",
        "## Lignage",
        "", LINEAGE, "",
        "## Tables",
        "",
        "| Zone | Table | Lignes | Version | Fichiers | Taille | Rôle | Alimentée par |",
        "|---|---|---:|---:|---:|---:|---|---|",
    ]
    details = []
    curated_dt = None
    for zone, name, role, feeder in TABLES:
        try:
            dt = DeltaTable(f"s3://{zone}/{name}", storage_options=OPTS)
        except Exception as e:  # noqa: BLE001 : table pas encore créée (job batch jamais lancé, par exemple)
            out.append(f"| {zone} | `{name}` | — | — | — | — | {role} | {feeder} — *absente : {type(e).__name__}* |")
            continue
        rows = dt.to_pyarrow_table().num_rows
        files = pa.table(dt.get_add_actions(flatten=True)).to_pylist()
        size = sum(f["size_bytes"] for f in files)
        out.append(f"| {zone} | `{name}` | {rows} | {dt.version()} | {len(files)} | {human(size)} | {role} | {feeder} |")
        details.append((zone, name, dt))
        if (zone, name) == ("curated", "events"):
            curated_dt = dt
    out += ["", "## Schémas", ""]
    for zone, name, dt in details:
        cols = ", ".join(f"`{f.name}` {f.type}" for f in dt.schema().fields)
        part = dt.metadata().partition_columns
        out += [f"### {zone}/{name}", "", cols, "", f"Partitionnement : {', '.join(part) if part else 'aucun'}.", ""]
    out += ["## Historique des transactions (3 dernières par table)", ""]
    for zone, name, dt in details:
        out.append(f"**{zone}/{name}**")
        for h in dt.history(3):
            ts = datetime.fromtimestamp(h["timestamp"] / 1000, timezone.utc).strftime("%H:%M:%S")
            out.append(f"- v{h.get('version', '?')} {ts} — {h.get('operation', '?')}")
        out.append("")
    if curated_dt is not None:
        v = curated_dt.version()
        out += ["## Voyage dans le temps (`curated/events`)", "",
                "Delta conserve chaque version : on relit la table telle qu'elle était, sans copie de sauvegarde. Nombre de lignes à quelques versions :", "",
                "| Version | Lignes |", "|---:|---:|"]
        for ver in sorted({0, max(v // 2, 0), v}):
            t = DeltaTable(f"s3://curated/events", storage_options=OPTS, version=ver)
            out.append(f"| {ver} | {t.to_pyarrow_table().num_rows} |")
        out += ["", "```python", "DeltaTable('s3://curated/events', version=N).to_pyarrow_table()   # état à la version N",
                "# Spark : spark.read.format('delta').option('versionAsOf', N).load('s3a://curated/events')", "```", ""]
    target = ROOT / "docs" / "architecture" / "data-catalog.md"
    target.write_text("\n".join(out), encoding="utf-8")
    print(f"catalogue écrit : {target.relative_to(ROOT)} ({len(details)} tables)")
    return 0


if __name__ == "__main__":
    sys.exit(main())

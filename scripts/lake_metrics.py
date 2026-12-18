#!/usr/bin/env python3
"""Mesures RÉELLES du lac de données (chantier 4 de l'audit, point 6) : débit, latence p50/p95/p99 par requête de flux, retard Kafka, fraîcheur par étape, fichiers Delta, mémoire du driver,
exécutions Airflow et files de publication en attente. LECTURE SEULE : aucune donnée n'est modifiée, aucun secret n'est affiché. Les valeurs sont celles du moment ; un test de charge est
nécessaire pour une capacité (ce script la mesure sous la charge présente, il ne la simule pas).

    .venv/Scripts/python scripts/lake_metrics.py --samples 30 --interval 2     # échantillonne le flux 30 fois, une fois toutes les 2 s
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "Backend" / "data" / "database"))
from common import env, pg_superuser  # noqa: E402

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

DRIVER = "http://localhost:14040/metrics/prometheus/"
QUERIES = ("raw_events", "process_events", "windows_1m", "stock_levels")
lines: list[str] = []


def say(msg: str = "") -> None:
    print(msg, flush=True)
    lines.append(msg)


def pct(values: list[float], p: float) -> float | None:
    if not values:
        return None
    s = sorted(values)
    return s[min(len(s) - 1, max(0, round(p / 100 * (len(s) - 1))))]


def driver_samples(n: int, interval: float) -> dict[str, dict[str, list[float]]]:
    out: dict[str, dict[str, list[float]]] = {q: {"latency_ms": [], "input_rate": [], "processing_rate": []} for q in QUERIES}
    for i in range(n):
        try:
            text = urllib.request.urlopen(DRIVER, timeout=5).read().decode("utf-8", "replace")
        except Exception:  # noqa: BLE001 : l'échantillon manque, il n'est pas inventé
            time.sleep(interval)
            continue
        for q in QUERIES:
            for key, name in (("latency_ms", "latency"), ("input_rate", "inputRate_total"), ("processing_rate", "processingRate_total")):
                m = re.search(rf"streaming_{q}_{name}_Value\{{[^}}]*\}}\s+([0-9.eE+-]+)", text)
                if m:
                    out[q][key].append(float(m.group(1)))
        if i < n - 1:
            time.sleep(interval)
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--samples", type=int, default=30)
    ap.add_argument("--interval", type=float, default=2.0)
    a = ap.parse_args()
    now = dt.datetime.now(dt.timezone.utc)
    say(f"# Mesures du lac — {now.strftime('%Y-%m-%d %H:%M UTC')} (lecture seule, charge présente)\n")

    say("## Flux Spark : débit et latence par requête (échantillons du pilote, %d échantillons toutes les %.0f s)" % (a.samples, a.interval))
    say("| requête | échantillons | latence p50 / p95 / p99 (ms) | débit entrant moyen (lignes/s) | débit traité moyen (lignes/s) |")
    say("|---|---|---|---|---|")
    samples = driver_samples(a.samples, a.interval)
    for q, d in samples.items():
        lat = d["latency_ms"]
        mean = lambda v: f"{sum(v) / len(v):.1f}" if v else "n/d"  # noqa: E731
        say(f"| {q} | {len(lat)} | {' / '.join(f'{pct(lat, p):.0f}' if lat else 'n/d' for p in (50, 95, 99))} | {mean(d['input_rate'])} | {mean(d['processing_rate'])} |")

    with pg_superuser() as c:
        cur = c.cursor()
        cur.execute("SELECT now()")
        now = cur.fetchone()[0]                          # horloge de la base : référence des âges
        say("\n## Fraîcheur par étape (maintenant − dernier signe de vie)")
        cur.execute("SELECT pipeline, last_batch_id, last_event_time, processed_at, heartbeat_at, events_valid, events_invalid, events_duplicate, events_late FROM analytics.pipeline_status ORDER BY 1")
        say("| étape | dernier lot | âge du dernier événement | âge du dernier traitement | âge du battement | valides | invalides | doublons | tardifs |")
        say("|---|---|---|---|---|---|---|---|---|")
        age = lambda t: "n/d" if t is None else f"{(now - t).total_seconds():.0f} s"  # noqa: E731
        for r in cur.fetchall():
            say(f"| {r[0]} | {r[1]} | {age(r[2])} | {age(r[3])} | {age(r[4])} | {r[5]} | {r[6]} | {r[7]} | {r[8]} |")
        say("\n## Retard et progression (offsets ingérés, traités, trous)")
        cur.execute("SELECT o.topic, o.partition_id, o.next_offset, p.next_offset FROM analytics.ingest_offsets o LEFT JOIN analytics.curated_progress p USING (topic, partition_id) ORDER BY 1, 2")
        rows = cur.fetchall()
        lag = {}
        try:
            from confluent_kafka import Consumer, TopicPartition
            cons = Consumer({"bootstrap.servers": f"127.0.0.1:{os.environ.get('KAFKA_EXTERNAL_PORT', '19092')}", "group.id": "reloop-metrics-readonly", "enable.auto.commit": False})
            for t, p, _, _ in rows:
                lo, hi = cons.get_watermark_offsets(TopicPartition(t, p), timeout=5)
                lag[(t, p)] = (lo, hi)
            cons.close()
        except Exception as e:  # noqa: BLE001
            say(f"(offsets de fin Kafka indisponibles : {type(e).__name__})")
        say("| topic | partition | Kafka début / fin | raw ingéré jusqu'à | traité jusqu'à | retard raw | retard traitement |")
        say("|---|---|---|---|---|---|---|")
        for t, p, raw_next, proc_next in rows:
            lo, hi = lag.get((t, p), (None, None))
            say(f"| {t} | {p} | {lo} / {hi} | {raw_next} | {proc_next} | {hi - raw_next if hi is not None else 'n/d'} | {hi - proc_next if hi is not None and proc_next is not None else 'n/d'} |")
        cur.execute("SELECT count(*), coalesce(sum(lost_messages), 0) FROM analytics.ingest_gaps")
        say(f"\nTrous d'offsets déclarés : {cur.fetchone()}")

        say("\n## Files de publication et d'envoi en attente")
        for label, sql in (("publications Delta PENDING ou FAILED", "SELECT count(*) FROM analytics.weekly_report_publications WHERE status <> 'DONE'"),
                           ("demandes de rapport RUNNING ou PENDING", "SELECT count(*) FROM analytics.weekly_report_requests WHERE status IN ('PENDING','RUNNING')"),
                           ("notifications de rapport en SENDING ou UNCERTAIN", "SELECT count(*) FROM analytics.weekly_report_notifications WHERE status IN ('SENDING','UNCERTAIN')"),
                           ("e-mails clients en attente", "SELECT count(*) FROM orders.customer_emails WHERE status = 'PENDING'"),
                           ("e-mails clients abandonnés", "SELECT count(*) FROM orders.customer_emails WHERE status = 'FAILED'"),
                           ("événements outbox non publiés (orders)", "SELECT count(*) FROM orders.outbox_events WHERE published_at IS NULL")):
            cur.execute(sql)
            say(f"- {label} : {cur.fetchone()[0]}")

    say("\n## Fichiers Delta par table (petits fichiers = coût de lecture)")
    try:
        from deltalake import DeltaTable
        opts = {"AWS_ENDPOINT_URL": f"http://127.0.0.1:{os.environ.get('MINIO_API_PORT', '19000')}", "AWS_ACCESS_KEY_ID": env("MINIO_LAKE_BACKUP_ACCESS_KEY"), "AWS_SECRET_ACCESS_KEY": env("MINIO_LAKE_BACKUP_SECRET_KEY"),
                "AWS_REGION": "us-east-1", "AWS_ALLOW_HTTP": "true", "AWS_S3_ALLOW_UNSAFE_RENAME": "true"}
        say("| table | version | fichiers | taille (Mo) |")
        say("|---|---|---|---|")
        for bucket, name in (("raw", "events"), ("staging", "events_valid"), ("staging", "quarantine"), ("curated", "events"), ("consumption", "sales_by_minute"), ("consumption", "weekly_revenue")):
            try:
                t = DeltaTable(f"s3://{bucket}/{name}", storage_options=opts)
                import pyarrow as pa
                add = pa.table(t.get_add_actions(flatten=True))
                say(f"| {bucket}/{name} | {t.version()} | {add.num_rows} | {sum(add.column('size_bytes').to_pylist()) / 1e6:.1f} |")
            except Exception as e:  # noqa: BLE001
                say(f"| {bucket}/{name} | illisible ({type(e).__name__}) | | |")
    except ImportError:
        say("(deltalake absent)")

    say("\n## Mémoire et processeur des conteneurs du lac (instantané)")
    out = subprocess.run(["docker", "stats", "--no-stream", "--format", "{{.Name}}|{{.MemUsage}}|{{.CPUPerc}}"], capture_output=True, text=True, encoding="utf-8").stdout
    for line in out.splitlines():
        n, mem, cpu = line.split("|")
        if any(k in n for k in ("spark-streaming", "airflow-scheduler", "kafka-1", "minio-1", "flink-taskmanager", "postgres-1")):
            say(f"- {n.replace('reloop-market-', '')} : {mem} ; CPU {cpu}")

    say("\n## Exécutions Airflow (dernières 24 h)")
    try:
        for dag in ("reloop_weekly_revenue_report", "reloop_weekly_revenue_requests", "reloop_pipeline_monitor", "reloop_event_contract_check"):
            d = json.loads(urllib.request.urlopen(f"http://127.0.0.1:18085/api/v1/dags/{dag}/dagRuns?limit=200&order_by=-execution_date", timeout=10).read())
            recent = [r for r in d["dag_runs"] if r["start_date"] and dt.datetime.fromisoformat(r["start_date"]) > now - dt.timedelta(hours=24)]
            states: dict[str, int] = {}
            for r in recent:
                states[r["state"]] = states.get(r["state"], 0) + 1
            durs = sorted((dt.datetime.fromisoformat(r["end_date"]) - dt.datetime.fromisoformat(r["start_date"])).total_seconds() for r in recent if r.get("end_date"))
            say(f"- {dag} : {states} ; durée p50 / p95 : {pct(durs, 50) or 0:.0f} / {pct(durs, 95) or 0:.0f} s")
    except Exception as e:  # noqa: BLE001
        say(f"(Airflow illisible : {type(e).__name__})")
    out_file = ROOT / "docs" / "evidence" / f"lake-mesures-{now.strftime('%Y%m%dT%H%M%SZ')}.md"
    out_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
    say(f"\ncompte rendu : {out_file.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

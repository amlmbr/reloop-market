#!/usr/bin/env python3
"""Mesures des 5V de ReLoop sur la pile RÉELLE (Volume, Vélocité, Variété, Véracité, Valeur). Chaque nombre vient d'une requête ou d'une mesure : rien n'est estimé ni extrapolé.

    python scripts/measure_5v.py volume|velocity|variety|veracity|value|all [--runs 15] [--burst 10000] [--json docs/evidence/5v-mesures-AAAAMMJJ.json]

Règles : lecture seule sur les bases (sauf les références de test que la vélocité crée puis remet en ordre par réapprovisionnement : aucune ligne dérivée n'est supprimée) ; la charge synthétique est BORNÉE (--burst) et
présentée comme telle : un petit jeu n'est jamais présenté comme « plusieurs millions d'événements traités ». Les percentiles sont calculés sur un nombre d'exécutions annoncé :
avec peu d'exécutions, p99 n'est que le maximum observé. Le dossier `.env` n'est lu que pour les identifiants MinIO du pipeline (jamais affichés).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import statistics
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT / "tests" / "integration" / "auth", ROOT / "Backend" / "data" / "database", ROOT / "Backend" / "data" / "event-generator"):
    sys.path.insert(0, str(p))
import kc  # noqa: E402
from common import pg_superuser  # noqa: E402
from confluent_kafka import Consumer, Producer, TopicPartition  # noqa: E402
from confluent_kafka.admin import AdminClient  # noqa: E402

BOOT, INSIGHTS, MAILPIT, FLINK = "127.0.0.1:19092", "http://127.0.0.1:8005", "http://127.0.0.1:18025", "http://127.0.0.1:18082"
TOPICS = ["reloop.orders.events", "reloop.inventory.events", "reloop.payments.events", "reloop.repairs.events"]
PROFILES = ["compose", "--profile", "core", "--profile", "data", "--profile", "flink"]
GEN = ROOT / "Backend" / "data" / "event-generator" / "generate.py"


def load_env() -> None:
    for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip())


def delta_table(bucket: str, name: str):
    from deltalake import DeltaTable
    opts = {"AWS_ENDPOINT_URL": "http://127.0.0.1:19000", "AWS_ACCESS_KEY_ID": os.environ["MINIO_SPARK_ACCESS_KEY"], "AWS_SECRET_ACCESS_KEY": os.environ["MINIO_SPARK_SECRET_KEY"],
            "AWS_REGION": "us-east-1", "AWS_ALLOW_HTTP": "true", "AWS_S3_ALLOW_UNSAFE_RENAME": "true"}
    return DeltaTable(f"s3://{bucket}/{name}", storage_options=opts)


def q(sql: str, params=()):
    with pg_superuser() as c:
        c.autocommit = True
        return c.execute(sql, params).fetchall()


def pct(values: list[float], p: float) -> float:
    s = sorted(values)
    k = max(0, min(len(s) - 1, int(round(p / 100 * (len(s) - 1)))))
    return round(s[k], 3)


def dist(values: list[float]) -> dict:
    return {"n": len(values), "min": round(min(values), 3), "p50": pct(values, 50), "p95": pct(values, 95), "p99": pct(values, 99), "max": round(max(values), 3),
            "mean": round(statistics.mean(values), 3), "note": "avec ce nombre d'exécutions, p99 est le maximum observé" if len(values) < 100 else ""}


# ---- VOLUME --------------------------------------------------------------------------------------------------------------------------------------
def volume() -> dict:
    admin = AdminClient({"bootstrap.servers": BOOT})
    consumer = Consumer({"bootstrap.servers": BOOT, "group.id": "measure-5v", "enable.auto.commit": False})
    topics = {}
    for t in TOPICS:
        meta = admin.list_topics(t, timeout=15).topics[t]
        per = {}
        for p in meta.partitions:
            lo, hi = consumer.get_watermark_offsets(TopicPartition(t, p), timeout=15)
            per[p] = {"first_offset": lo, "next_offset": hi, "retained": hi - lo}
        topics[t] = {"partitions": len(per), "retained_messages": sum(x["retained"] for x in per.values()), "ever_written": sum(x["next_offset"] for x in per.values()), "per_partition": per}
    consumer.close()
    zones = {}
    for bucket, name in (("raw", "events"), ("staging", "events_valid"), ("staging", "quarantine"), ("curated", "events"), ("consumption", "stock_levels"), ("consumption", "sales_by_minute"),
                         ("consumption", "alerts"), ("consumption", "weekly_revenue")):
        try:
            dt = delta_table(bucket, name)
            import pyarrow as pa
            adds = pa.table(dt.get_add_actions(flatten=True)).to_pylist()
            zones[f"{bucket}/{name}"] = {"files": len(adds), "bytes": sum(a.get("size_bytes", 0) for a in adds), "rows": sum(a.get("num_records", 0) or 0 for a in adds), "version": dt.version()}
        except Exception as e:  # noqa: BLE001
            zones[f"{bucket}/{name}"] = {"error": type(e).__name__}
    daily = q("SELECT date_trunc('day', window_start)::date, sum(orders) FROM analytics.sales_by_minute GROUP BY 1 ORDER BY 1 DESC LIMIT 14")
    return {
        "kafka": topics,
        "kafka_retention": "7 jours (défaut du broker, cleanup.policy=delete) ; l'historique complet est dans la zone curated",
        "delta": zones,
        "postgres": {"database_bytes": q("SELECT pg_database_size('reloop')")[0][0],
                     "analytics_tables": {t: n for t, n in q("SELECT relname, n_live_tup FROM pg_stat_user_tables WHERE schemaname = 'analytics' ORDER BY n_live_tup DESC LIMIT 12")}},
        "orders_per_day_last_14_days": [{"day": str(d), "orders": int(n)} for d, n in daily],
        "scale_statement": "volumes d'un jeu de démonstration de développement (dizaines de milliers d'événements) : aucune affirmation de plusieurs millions d'événements traités",
    }


# ---- VÉLOCITÉ ------------------------------------------------------------------------------------------------------------------------------------
def flink_state() -> str:
    try:
        jobs = httpx.get(f"{FLINK}/jobs/overview", timeout=5).json()["jobs"]
        return jobs[0]["state"] if jobs else "NOJOB"
    except Exception:  # noqa: BLE001
        return "UNREACHABLE"


def ensure_flink() -> None:
    if flink_state() != "RUNNING":
        subprocess.run(["docker", *PROFILES, "up", "-d", "flink-jobmanager", "flink-taskmanager"], capture_output=True, text=True, timeout=300)
        deadline = time.time() + 300
        while flink_state() != "RUNNING" and time.time() < deadline:
            time.sleep(5)
    assert flink_state() == "RUNNING", "le job Flink ne démarre pas"
    time.sleep(20)                                                      # rejeu initial depuis l'instantané


def generate(*args: str) -> dict:
    out = subprocess.run([sys.executable, str(GEN), "--bootstrap", BOOT, *args], capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout.strip().splitlines()[-1])


def one_alert_run(token: str) -> dict:
    s = generate("--scenario", "lowstock")
    product = s["expected"]["low_stock_product"]
    key = f"LOW_STOCK:{product}:1"
    t0 = time.time()
    stamps: dict[str, float] = {}
    incident_id = None
    deadline = t0 + 180
    while time.time() < deadline and len(stamps) < 4:
        if "flink" not in stamps and q("SELECT 1 FROM analytics.alerts_shadow WHERE engine = 'FLINK' AND alert_key = %s AND active", (key,)):
            stamps["flink"] = time.time() - t0
        if "spark" not in stamps and q("SELECT 1 FROM analytics.alerts WHERE alert_key = %s AND active", (key,)):
            stamps["spark"] = time.time() - t0
            rows = q("SELECT id FROM analytics.alert_incidents WHERE alert_key = %s", (key,))
            incident_id = rows[0][0] if rows else None
        if "api" not in stamps and "spark" in stamps:
            r = httpx.get(f"{INSIGHTS}/v1/alert-incidents?q={product}&state=open", headers={"Authorization": f"Bearer {token}"}, timeout=10)
            if r.status_code == 200 and any(i["alert_key"] == key for i in r.json()["items"]):
                stamps["api"] = time.time() - t0
        if "email" not in stamps and incident_id:
            m = httpx.get(f"{MAILPIT}/api/v1/search", params={"query": f"ALERT-{incident_id}"}, timeout=10).json()
            if m.get("messages_count", 0) > 0:
                stamps["email"] = time.time() - t0
        time.sleep(0.05)
    return {"key": key, "incident": incident_id, **{k: round(v, 3) for k, v in stamps.items()}}


def resolve_test_alerts(results: list[dict]) -> None:
    """Remet les références de test en ordre PAR LES ÉVÉNEMENTS (réapprovisionnement) : les alertes se résolvent dans les deux moteurs et les incidents gardent leur historique.
    On ne supprime JAMAIS les lignes dérivées (alertes, incidents) : leurs événements restent dans Kafka, et un état effacé n'est plus celui que recalculerait un moteur."""
    for r in results:
        generate("--scenario", "restock", "--product", r["key"].split(":")[1])
    keys = [r["key"] for r in results]
    deadline = time.time() + 180
    while time.time() < deadline:
        if not q("SELECT 1 FROM analytics.alerts WHERE alert_key = ANY(%s) AND active", (keys,)) and not q("SELECT 1 FROM analytics.alerts_shadow WHERE alert_key = ANY(%s) AND active", (keys,)):
            return
        time.sleep(1)


def burst_load(n: int) -> dict:
    """Charge synthétique BORNÉE : n réceptions de stock saines (aucune alerte, aucun e-mail) sur n références neuves ; temps jusqu'à leur traitement par chaque moteur."""
    import generate as gen_module
    base = 996_000_000 + int(time.time()) % 1_000_000 * 10
    run_id = "5v" + str(int(time.time()))[-6:]
    g = gen_module.Gen(run_id, seed=int(time.time()))
    now = datetime.now(timezone.utc)
    for i in range(n):
        g.receipt(base + i, 1, 100, now)
    producer = Producer({"bootstrap.servers": BOOT, "enable.idempotence": True, "acks": "all", "linger.ms": 5, "queue.buffering.max.messages": 200000})
    loads_before = flink_metric("baseline_loads")
    t0 = time.time()
    for topic, key, value in g.sent:
        while True:
            try:
                producer.produce(topic, key=key, value=value)
                break
            except BufferError:
                producer.poll(0.1)
        producer.poll(0)
    producer.flush(60)
    sent_at = time.time()
    res: dict = {"events": n, "synthetic": True, "producer_seconds": round(sent_at - t0, 3), "producer_events_per_second": round(n / max(sent_at - t0, 0.001), 1)}
    deadline = sent_at + 600
    while time.time() < deadline and not ("flink_seconds" in res and "spark_seconds" in res):
        if "flink_seconds" not in res and flink_metric("baseline_loads") - loads_before >= n:
            res["flink_seconds"] = round(time.time() - t0, 3)
        if "spark_seconds" not in res and q("SELECT count(*) FROM analytics.stock_levels WHERE product_id >= %s AND product_id < %s", (base, base + n))[0][0] >= n:
            res["spark_seconds"] = round(time.time() - t0, 3)
        time.sleep(0.25)
    for engine in ("flink", "spark"):
        if f"{engine}_seconds" in res:
            res[f"{engine}_events_per_second"] = round(n / res[f"{engine}_seconds"], 1)
    q("SELECT 1")
    # Les lignes de `stock_levels` de la rafale ne sont PAS supprimées : la zone `curated` garde ces événements, donc la vue provisoire doit les garder aussi (la consolidation
    # batch `spark-batch` les aurait sinon signalées comme manquantes : 10 000 clés d'écart mesurées, résorbées avec CONSOLIDATE_APPLY=true).
    res["note"] = f"{n} événements synthétiques sur {n} références ; durée mesurée de la publication au traitement complet (lecture depuis Kafka, état, écriture)"
    return res


def flink_metric(name: str) -> float:
    out = subprocess.run(["docker", "exec", "reloop-market-flink-taskmanager-1", "curl", "-s", "http://localhost:9249/metrics"], capture_output=True, text=True, timeout=30).stdout
    return sum(float(m.group(1)) for m in re.finditer(rf"^flink_taskmanager_job_task_operator_{name}\{{[^}}]*\}}\s+([0-9.eE+]+)", out, re.M))


def consumer_lag() -> dict:
    consumer = Consumer({"bootstrap.servers": BOOT, "group.id": "measure-5v", "enable.auto.commit": False})
    admin = AdminClient({"bootstrap.servers": BOOT})
    ends = {p: consumer.get_watermark_offsets(TopicPartition("reloop.inventory.events", p), timeout=15)[1] for p in range(3)}
    consumer.close()
    from confluent_kafka import ConsumerGroupTopicPartitions
    out: dict = {"end_offsets": ends}
    try:
        res = admin.list_consumer_group_offsets([ConsumerGroupTopicPartitions("flink-alerts-low-stock")])["flink-alerts-low-stock"].result(timeout=15)
        committed = {tp.partition: tp.offset for tp in res.topic_partitions if tp.topic == "reloop.inventory.events"}
        out["flink_committed"] = committed
        out["flink_lag_messages"] = sum(max(0, ends[p] - committed.get(p, ends[p])) for p in ends)
    except Exception as e:  # noqa: BLE001
        out["flink_error"] = type(e).__name__
    nxt = {r[0]: r[1] for r in q("SELECT partition_id, next_offset FROM analytics.ingest_offsets WHERE topic = 'reloop.inventory.events'")}
    out["spark_ingested_next_offset"] = nxt
    out["spark_ingest_lag_messages"] = sum(max(0, ends[p] - nxt.get(p, 0)) for p in ends)
    return out


def recovery() -> dict:
    t0 = time.time()
    subprocess.run(["docker", "restart", "reloop-market-flink-taskmanager-1"], capture_output=True, text=True, timeout=120)
    seen_down = False
    deadline = t0 + 300
    while time.time() < deadline:
        st = flink_state()
        seen_down |= st != "RUNNING"
        if seen_down and st == "RUNNING":
            break
        time.sleep(1)
    return {"flink_taskmanager_restart_to_running_seconds": round(time.time() - t0, 1), "job_state_after": flink_state()}


def velocity(runs: int, burst: int) -> dict:
    ensure_flink()
    pw = kc.seed_password()
    token = kc.login("reloop-admin-web", "admin.demo", pw).access_token
    results = []
    for i in range(runs):
        r = one_alert_run(token)
        results.append(r)
        print(f"  exécution {i + 1}/{runs} : {r}", flush=True)
    resolve_test_alerts(results)
    out: dict = {"alert_cycle_runs": results}
    for stage, label in (("flink", "événement -> alerte vue par Flink (shadow)"), ("spark", "événement -> alerte écrite par Spark (propriétaire)"), ("api", "événement -> incident visible par l'API"),
                         ("email", "événement -> e-mail dans le serveur de capture")):
        vals = [r[stage] for r in results if stage in r]
        out[label] = dist(vals) if vals else {"n": 0}
    out["alert_to_api_seconds"] = dist([r["api"] - r["spark"] for r in results if "api" in r and "spark" in r]) if any("api" in r for r in results) else {"n": 0}
    out["incident_to_email_seconds"] = dist([r["email"] - r["spark"] for r in results if "email" in r and "spark" in r]) if any("email" in r for r in results) else {"n": 0}
    out["throughput_burst"] = burst_load(burst)
    out["lag"] = consumer_lag()
    out["recovery"] = recovery()
    return out


# ---- VARIÉTÉ ------------------------------------------------------------------------------------------------------------------------------------
def variety() -> dict:
    from pymongo import MongoClient
    mongo_uri = os.environ.get("MONGO_URI")
    return {
        "sql": {"schemas": [r[0] for r in q("SELECT nspname FROM pg_namespace WHERE nspname IN ('orders','inventory','payments','repairs','assistant','analytics','catalog') ORDER BY 1")],
                "tables": q("SELECT count(*) FROM information_schema.tables WHERE table_schema IN ('orders','inventory','payments','repairs','assistant','analytics')")[0][0]},
        "documents_mongodb": "catalogue produits (documents JSON à schéma souple) : consulter la base `catalog` ; non reconstruit ici" if not mongo_uri else "voir MONGO_URI",
        "events_kafka": {"topics": TOPICS, "format": "JSON, enveloppe versionnée (contrat events/envelope.v1.json)"},
        "files_integrated": {"receipts": "CSV, XLSX et JSON (extraction, validation, exécution par l'assistant)", "exports_produits": "PDF, CSV, XLSX (rapports)", "lake": "Delta/Parquet sur MinIO (raw, staging, curated, consumption)"},
        "not_integrated": ["OCR ou ingestion de documents scannés", "flux de livraison sur Kafka", "catégorie de produit dans les événements"],
    }


# ---- VÉRACITÉ -----------------------------------------------------------------------------------------------------------------------------------
def veracity() -> dict:
    out: dict = {}
    raw = delta_table("raw", "events").to_pyarrow_table(columns=["topic"]).num_rows
    valid = delta_table("staging", "events_valid").to_pyarrow_table(columns=["event_id"]).num_rows
    quarantine = delta_table("staging", "quarantine").to_pyarrow_table(columns=["reasons"]).to_pylist()
    curated = delta_table("curated", "events").to_pyarrow_table(columns=["event_id", "is_late", "synthetic"]).to_pylist()
    reasons: dict[str, int] = {}
    for r in quarantine:
        for x in r["reasons"] or []:
            reasons[x] = reasons.get(x, 0) + 1
    out["zones"] = {"raw_rows": raw, "staging_valid_rows": valid, "quarantine_rows": len(quarantine), "curated_rows": len(curated), "duplicates_removed_between_valid_and_curated": valid - len(curated),
                    "late_events_in_curated": sum(1 for r in curated if r["is_late"]), "synthetic_events_in_curated": sum(1 for r in curated if r["synthetic"])}
    out["quarantine_reasons"] = dict(sorted(reasons.items(), key=lambda kv: -kv[1])[:10])
    out["curated_event_ids_unique"] = len({r["event_id"] for r in curated}) == len(curated)
    out["database_constraints"] = {"check": q("SELECT count(*) FROM pg_constraint c JOIN pg_namespace n ON n.oid = c.connamespace WHERE c.contype = 'c' AND n.nspname IN ('orders','inventory','payments','repairs','assistant','analytics')")[0][0],
                                   "foreign_keys": q("SELECT count(*) FROM pg_constraint c JOIN pg_namespace n ON n.oid = c.connamespace WHERE c.contype = 'f' AND n.nspname IN ('orders','inventory','payments','repairs','assistant','analytics')")[0][0],
                                   "unique_or_primary": q("SELECT count(*) FROM pg_constraint c JOIN pg_namespace n ON n.oid = c.connamespace WHERE c.contype IN ('u','p') AND n.nspname IN ('orders','inventory','payments','repairs','assistant','analytics')")[0][0]}
    out["reconciliation"] = "tests/integration/data/test_pipeline.py::test_batch_reconciliation_explains_every_streaming_difference ; test_stock_rebuilt_from_event_deltas_equals_the_inventory_tables ; test_flink_alerts.py (recalcul indépendant) ; test_weekly_report.py (recalcul indépendant)"
    out["pseudonymisation"] = "customer_id remplacé par un code pseudonyme dès la zone staging (ADR-015) ; test_pseudonymisation.py"
    return out


# ---- VALEUR -------------------------------------------------------------------------------------------------------------------------------------
def value() -> dict:
    inc = q("SELECT count(*), count(*) FILTER (WHERE resolved_at IS NOT NULL), count(*) FILTER (WHERE handling_state <> 'UNACKNOWLEDGED') FROM analytics.alert_incidents")[0]
    ack = q("SELECT percentile_cont(0.5) WITHIN GROUP (ORDER BY extract(epoch FROM e.occurred_at - i.opened_at)), count(*) FROM analytics.alert_events e JOIN analytics.alert_incidents i ON i.id = e.incident_id WHERE e.kind = 'ACKNOWLEDGED'")[0]
    notifs = q("SELECT status, count(*) FROM analytics.notification_outbox GROUP BY 1 ORDER BY 2 DESC")
    reports = q("SELECT count(*), count(DISTINCT week_start), count(*) FILTER (WHERE revision > 1) FROM analytics.weekly_revenue_reports")[0]
    return {
        "observed": {"alert_incidents_total": inc[0], "resolved": inc[1], "with_human_handling": inc[2], "median_seconds_to_acknowledge": None if ack[0] is None else round(float(ack[0]), 1), "acknowledgements": ack[1],
                     "notifications_by_status": {s: n for s, n in notifs}, "weekly_reports": {"revisions": reports[0], "weeks": reports[1], "corrections": reports[2]}},
        "caveat": "observations sur des données de démonstration et de recette : elles prouvent que les fonctions marchent, pas un gain d'exploitation réel",
        "hypotheses_not_measured": ["le rapport hebdomadaire remplacerait une consolidation manuelle hebdomadaire de tableur (durée non mesurée)", "l'alerte de stock avant rupture réduirait les commandes bloquées (aucune donnée réelle d'exploitation)"],
        "objectives": ["alerte visible par l'API en moins de 30 s après l'événement (objectif) ; le résultat mesuré est dans `velocity`", "aucun e-mail en double par révision de rapport (garanti par contrainte, testé)"],
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("part", choices=["volume", "velocity", "variety", "veracity", "value", "all"])
    ap.add_argument("--runs", type=int, default=15)
    ap.add_argument("--burst", type=int, default=10000)
    ap.add_argument("--json", default=None)
    a = ap.parse_args()
    load_env()
    parts = {"volume": volume, "variety": variety, "veracity": veracity, "value": value, "velocity": lambda: velocity(a.runs, a.burst)}
    todo = list(parts) if a.part == "all" else [a.part]
    out = {"measured_at": datetime.now(timezone.utc).isoformat(), "host": "poste de développement (Docker Desktop, WSL2)"}
    for name in todo:
        print(f"== {name}", flush=True)
        out[name] = parts[name]()
    text = json.dumps(out, indent=2, ensure_ascii=False, default=str)
    if a.json:
        Path(a.json).write_text(text, encoding="utf-8")
        print(f"écrit : {a.json}")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())

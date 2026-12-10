#!/usr/bin/env python3
"""Job Spark BATCH du rapport hebdomadaire du chiffre d'affaires (ADR-035). Lancé par le DAG Airflow `reloop_weekly_revenue_report` via spark-submit.

    curated (Delta, dédoublonné, version figée) ──► agrégats Spark (semaine demandée + semaine précédente) ──► règles de définitions.assemble ──► PostgreSQL (analytics.weekly_revenue_reports)
                                                                                                              └─► Delta consumption/weekly_revenue (+ _daily)

Le calcul est RÉEL (Spark lit `curated` sur MinIO) ; aucun total ne vient d'un modèle de langage. La version Delta de `curated` lue est enregistrée : le rapport est reproductible.
Exclusions explicites (chacune est comptée et déclarée dans le rapport) : événements synthétiques de recette, doublons de paiement ou de remboursement, tentatives refusées.

    spark-submit weekly_revenue_job.py --week-start 2026-12-07 --run-id <id> --trigger SCHEDULED
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))   # le paquet reloop_reporting (dossier des DAGs)

from pyspark.sql import SparkSession, Window  # noqa: E402
from pyspark.sql import functions as F  # noqa: E402

from reloop_reporting import definitions, periods, store  # noqa: E402

CURATED, QUARANTINE = "s3a://curated/events", "s3a://staging/quarantine"
C_WEEKLY, C_DAILY = "s3a://consumption/weekly_revenue", "s3a://consumption/weekly_revenue_daily"
PARIS = periods.TZ_NAME


def build_spark() -> SparkSession:
    return (SparkSession.builder.appName("reloop-weekly-revenue")
            .config("spark.sql.extensions", "io.delta.sql.DeltaSparkSessionExtension")
            .config("spark.sql.catalog.spark_catalog", "org.apache.spark.sql.delta.catalog.DeltaCatalog")
            .config("spark.sql.session.timeZone", "UTC").config("spark.sql.ansi.enabled", "false").config("spark.sql.shuffle.partitions", "4")
            .config("spark.hadoop.fs.s3a.endpoint", os.environ.get("S3_ENDPOINT", "http://minio:9000")).config("spark.hadoop.fs.s3a.path.style.access", "true")
            .config("spark.hadoop.fs.s3a.connection.ssl.enabled", "false").config("spark.hadoop.fs.s3a.access.key", os.environ["S3_ACCESS_KEY"])
            .config("spark.hadoop.fs.s3a.secret.key", os.environ["S3_SECRET_KEY"]).config("spark.ui.enabled", "false").getOrCreate())


def ts(dt) -> "F.Column":
    """Instant UTC exact (la session Spark est en UTC) : jamais de conversion implicite selon le fuseau de la machine."""
    return F.lit(dt.strftime("%Y-%m-%d %H:%M:%S")).cast("timestamp")


def payload(path: str):
    return F.get_json_object(F.col("payload"), path)


def money_frames(curated):
    """Paiements confirmés, remboursements et créations de commande, DÉDOUBLONNÉS par événement métier, hors données synthétiques.

    ATTENTION, le numéro de commande n'est PAS unique dans le temps : chaque remise à zéro de la base de développement rejoue les mêmes numéros (475 des 1 119 numéros réels
    apparaissent plusieurs fois entre novembre et décembre). Un paiement est donc rattaché à la création de commande la PLUS RÉCENTE portant le même numéro AVANT lui
    (voir `asof`), jamais à « la » commande de ce numéro."""
    real = curated.where(~F.coalesce(F.col("synthetic"), F.lit(False)))
    succ = (real.where("event_type = 'payment.succeeded'")
            .select("event_id", "order_id", "amount_cents", "occurred_at", F.coalesce(payload("$.payment_id"), F.concat(F.lit("evt:"), F.col("event_id"))).alias("pkey"),
                    F.coalesce(payload("$.provider"), F.lit("INCONNU")).alias("provider"), F.coalesce(payload("$.currency"), F.lit("XXX")).alias("currency"))
            .withColumn("rn", F.row_number().over(Window.partitionBy("pkey").orderBy("occurred_at", "event_id"))))
    refunds = (real.where("event_type = 'payment.refunded'")
               .select("event_id", "order_id", "amount_cents", "occurred_at",
                       F.coalesce(payload("$.refund_reference"), F.concat_ws(":", payload("$.payment_id"), F.col("amount_cents").cast("string")), F.col("event_id")).alias("rkey"),
                       F.coalesce(payload("$.provider"), F.lit("INCONNU")).alias("provider"), F.coalesce(payload("$.currency"), F.lit("XXX")).alias("currency"))
               .withColumn("rn", F.row_number().over(Window.partitionBy("rkey").orderBy("occurred_at", "event_id"))))
    orders = (real.where("event_type = 'order.created'")
              .select("event_id", "order_id", "total_cents", "occurred_at", F.coalesce(payload("$.currency"), F.lit("XXX")).alias("currency"))
              .withColumn("next_at", F.lead("occurred_at").over(Window.partitionBy("order_id").orderBy("occurred_at", "event_id"))))
    declined = real.where("event_type = 'payment.declined'").select("event_id", "occurred_at", F.coalesce(payload("$.currency"), F.lit("XXX")).alias("currency"))
    return real, succ, refunds, orders, declined


def asof(left, right, left_key: str, right_cols: dict[str, str]):
    """Pour chaque ligne de `left` (clé unique `left_key`), la ligne de `right` de MÊME numéro de commande la plus récente ANTÉRIEURE ou égale ; colonnes de `right` renommées selon
    `right_cols` ({colonne: alias}), nulles s'il n'y en a aucune."""
    j = left.alias("d").join(right.alias("r"), (F.col("d.order_id") == F.col("r.order_id")) & (F.col("r.occurred_at") <= F.col("d.occurred_at")), "left")
    ranked = j.withColumn("_rn", F.row_number().over(Window.partitionBy(F.col(f"d.{left_key}")).orderBy(F.col("r.occurred_at").desc_nulls_last(), F.col("r.event_id").desc_nulls_last())))
    return ranked.where("_rn = 1").select("d.*", *[F.col(f"r.{c}").alias(a) for c, a in right_cols.items()])


def aggregate(spark, curated, period: periods.ReportPeriod) -> dict:
    real, succ_all, ref_all, orders, declined = money_frames(curated)
    s, e = ts(period.start_utc), ts(period.end_utc)

    def inside(df, col="occurred_at"):
        return df.where((F.col(col) >= s) & (F.col(col) < e))

    succ, refunds = succ_all.where("rn = 1"), ref_all.where("rn = 1")
    succ_w, ref_w, ord_w = inside(succ), inside(refunds), inside(orders)
    succ_m = asof(succ_w, orders, "pkey", {"event_id": "o_event", "total_cents": "o_total"}).withColumn("order_key", F.coalesce(F.col("o_event"), F.concat(F.lit("orphan:"), F.col("order_id").cast("string")))).cache()
    local_day = lambda: F.date_format(F.from_utc_timestamp("occurred_at", PARIS), "yyyy-MM-dd")  # noqa: E731

    gross = {(r["currency"], r["provider"]): (int(r["cents"]), int(r["n"])) for r in succ_m.groupBy("currency", "provider").agg(F.sum("amount_cents").alias("cents"), F.count("*").alias("n")).collect()}
    refd = {(r["currency"], r["provider"]): (int(r["cents"]), int(r["n"])) for r in ref_w.groupBy("currency", "provider").agg(F.sum("amount_cents").alias("cents"), F.count("*").alias("n")).collect()}
    by_provider = [{"currency": c, "provider": p, "gross_cents": gross.get((c, p), (0, 0))[0], "gross_count": gross.get((c, p), (0, 0))[1],
                    "refund_cents": refd.get((c, p), (0, 0))[0], "refund_count": refd.get((c, p), (0, 0))[1]} for c, p in sorted(set(gross) | set(refd))]

    day_gross = {(r["day"], r["currency"]): (int(r["cents"]), int(r["n"])) for r in
                 succ_m.withColumn("day", local_day()).groupBy("day", "currency").agg(F.sum("amount_cents").alias("cents"), F.countDistinct("order_key").alias("n")).collect()}
    day_ref = {(r["day"], r["currency"]): int(r["cents"]) for r in
               ref_w.withColumn("day", local_day()).groupBy("day", "currency").agg(F.sum("amount_cents").alias("cents")).collect()}
    by_day = [{"day": d, "currency": c, "gross_cents": day_gross.get((d, c), (0, 0))[0], "refund_cents": day_ref.get((d, c), 0), "paid_orders": day_gross.get((d, c), (0, 0))[1]}
              for d, c in sorted(set(day_gross) | set(day_ref))]

    # Ventes : commandes CRÉÉES dans la semaine qui ont reçu un paiement confirmé entre leur création et la création suivante du même numéro (ou sans limite si aucune)
    paid_orders_created = ord_w.alias("o").join(succ.alias("p"), (F.col("o.order_id") == F.col("p.order_id")) & (F.col("p.occurred_at") >= F.col("o.occurred_at"))
                                                & (F.col("o.next_at").isNull() | (F.col("p.occurred_at") < F.col("o.next_at"))), "left_semi")
    sales = [{"currency": r["currency"], "sales_cents": int(r["cents"])} for r in paid_orders_created.groupBy("currency").agg(F.sum("total_cents").alias("cents")).collect()]
    paid_orders = [{"currency": r["currency"], "n": int(r["n"])} for r in succ_m.groupBy("currency").agg(F.countDistinct("order_key").alias("n")).collect()]
    created = [{"currency": r["currency"], "n": int(r["n"])} for r in ord_w.groupBy("currency").agg(F.countDistinct("event_id").alias("n")).collect()]
    declined_n = [{"currency": r["currency"], "n": int(r["n"])} for r in inside(declined).groupBy("currency").agg(F.count("*").alias("n")).collect()]

    money_types = ["payment.succeeded", "payment.refunded", "payment.declined", "order.created"]
    synthetic_excluded = inside(curated.where(F.coalesce(F.col("synthetic"), F.lit(False)) & F.col("event_type").isin(money_types))).count()
    late = inside(real.where(F.col("event_type").isin(money_types) & F.coalesce(F.col("is_late"), F.lit(False)))).count()
    try:
        quarantined = inside(spark.read.format("delta").load(QUARANTINE), "quarantined_at").count()
    except Exception:  # noqa: BLE001 : table de quarantaine absente = aucune quarantaine
        quarantined = 0
    # Remboursements : rattachés au paiement le plus récent du même numéro AVANT eux ; « sur-remboursé » = total remboursé d'un paiement supérieur à son montant
    ref_m = asof(refunds, succ, "rkey", {"pkey": "p_key", "amount_cents": "p_amount"})
    over = (ref_m.where(F.col("p_key").isNotNull()).groupBy("p_key").agg(F.sum("amount_cents").alias("refunded"), F.max("p_amount").alias("paid"), F.max("occurred_at").alias("last_refund"))
            .where((F.col("refunded") > F.col("paid"))))
    quality = {
        "duplicate_payments": inside(succ_all.where("rn > 1")).count(),
        "duplicate_refunds": inside(ref_all.where("rn > 1")).count(),
        "late_events": late, "quarantined_events": quarantined, "synthetic_excluded": synthetic_excluded,
        "orphan_payments": succ_m.where(F.col("o_event").isNull()).count(),
        "amount_mismatch": succ_m.where(F.col("o_event").isNotNull() & (F.col("amount_cents") != F.col("o_total"))).count(),
        "refunds_without_payment": inside(ref_m).where(F.col("p_key").isNull()).count(),
        "over_refunded_orders": inside(over, "last_refund").count(),
    }
    repairs = {r["event_type"]: int(r["n"]) for r in inside(real.where(F.col("event_type").startswith("repair."))).groupBy("event_type").agg(F.count("*").alias("n")).collect()}
    return {"by_provider": by_provider, "by_day": by_day, "sales": sales, "paid_orders": paid_orders, "created_orders": created, "declined": declined_n, "quality": quality,
            "repairs": {"requested": repairs.get("repair.requested", 0), "accepted": repairs.get("repair.accepted", 0), "completed": repairs.get("repair.completed", 0),
                        "cancelled": repairs.get("repair.cancelled", 0)}}


def pilotage_from_db(conn, period: periods.ReportPeriod, repairs: dict) -> dict:
    with conn.cursor() as cur:
        cur.execute("SELECT count(*) FILTER (WHERE active), count(*) FILTER (WHERE active AND severity = 'CRITICAL') FROM alerts WHERE alert_type = 'LOW_STOCK'")
        active, critical = cur.fetchone()
        cur.execute("SELECT count(*) FROM alerts WHERE alert_type = 'LOW_STOCK' AND raised_at >= %s AND raised_at < %s", (period.start_utc, period.end_utc))
        raised = cur.fetchone()[0]
    conn.rollback()
    return {"repairs": repairs, "low_stock_raised_in_week": int(raised), "snapshot": {"active_low_stock": int(active), "critical_low_stock": int(critical)},
            "deliveries": {"available": False, "reason": "aucun événement de livraison publié sur Kafka : indicateur indisponible"}}


def publish_delta(spark, report_id: int, revision: int, report: dict, period: periods.ReportPeriod, run_id: str, curated_version: int) -> None:
    """Tables de la zone `consumption` : une ligne par révision publiée (l'historique complet est conservé, jamais écrasé)."""
    head = spark.createDataFrame([(report_id, revision, period.week_start.isoformat(), period.label, report["currency"], report["gross_paid_cents"], report["refunds_cents"],
                                   report["net_cash_cents"], report["sales_cents"], report["paid_orders"], report["created_orders"], report["avg_basket_cents"],
                                   report["declined_attempts"], run_id, curated_version, report["fingerprint"])],
                                 "report_id bigint, revision int, week_start string, week_label string, currency string, gross_paid_cents bigint, refunds_cents bigint, "
                                 "net_cash_cents bigint, sales_cents bigint, paid_orders int, created_orders int, avg_basket_cents bigint, declined_attempts int, run_id string, "
                                 "curated_version bigint, fingerprint string").withColumn("published_at", F.current_timestamp())
    head.write.format("delta").mode("append").option("mergeSchema", "true").save(C_WEEKLY)
    daily = spark.createDataFrame([(report_id, revision, d["day"], d["gross_cents"], d["refund_cents"], d["net_cash_cents"], d["paid_orders"]) for d in report["detail"]["daily"]],
                                  "report_id bigint, revision int, day string, gross_cents bigint, refund_cents bigint, net_cash_cents bigint, paid_orders int")
    daily.write.format("delta").mode("append").option("mergeSchema", "true").save(C_DAILY)


def compute(spark, curated, period: periods.ReportPeriod, conn, with_previous: bool = True) -> dict:
    cur = aggregate(spark, curated, period)
    previous = None
    if with_previous:
        prev_period = periods.period_for_week(period.week_start - timedelta(days=7))
        prev_metrics = aggregate(spark, curated, prev_period)
        prev_metrics["pilotage"] = {"repairs": prev_metrics.pop("repairs")}
        previous = definitions.assemble(prev_period.label, [d.isoformat() for d in prev_period.local_days()], prev_metrics, None) if _has_activity(prev_metrics) else None
    repairs = cur.pop("repairs")
    cur["pilotage"] = pilotage_from_db(conn, period, repairs)
    return definitions.assemble(period.label, [d.isoformat() for d in period.local_days()], cur, previous)


def _has_activity(m: dict) -> bool:
    return bool(m["by_provider"] or m["created_orders"] or m["declined"])


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--week-start", required=True, help="lundi de la semaine (date locale Europe/Paris, AAAA-MM-JJ)")
    ap.add_argument("--run-id", required=True)
    ap.add_argument("--trigger", choices=["SCHEDULED", "MANUAL"], default="MANUAL")
    ap.add_argument("--requested-by", default=None)
    a = ap.parse_args()
    period = periods.period_for_week(date.fromisoformat(a.week_start))

    spark = build_spark()
    spark.sparkContext.setLogLevel("ERROR")
    curated_version = int(spark.sql(f"DESCRIBE HISTORY delta.`{CURATED}` LIMIT 1").select("version").first()[0])
    curated = spark.read.format("delta").option("versionAsOf", curated_version).load(CURATED).cache()    # version FIGÉE : tout le calcul lit le même état
    fresh = curated.agg(F.max("ingested_at")).first()[0]
    conn = store.connect()
    try:
        report = compute(spark, curated, period, conn)
        result = store.publish_report(conn, period=period, report=report, run_id=a.run_id, trigger_kind=a.trigger, requested_by=a.requested_by,
                                      curated_version=curated_version, fresh_until=fresh, calc_version=definitions.CALC_VERSION)
        if result.outcome != "UNCHANGED":
            publish_delta(spark, result.report_id, result.revision, report, period, a.run_id, curated_version)
    finally:
        conn.close()
    print("RAPPORT " + json.dumps({"report_id": result.report_id, "revision": result.revision, "outcome": result.outcome, "week": period.label, "week_start": period.week_start.isoformat(),
                                   "curated_version": curated_version, "fingerprint": report["fingerprint"], "gross_paid_cents": report["gross_paid_cents"],
                                   "net_cash_cents": report["net_cash_cents"], "paid_orders": report["paid_orders"], "change_summary": result.change_summary}))
    return 0


if __name__ == "__main__":
    sys.exit(main())

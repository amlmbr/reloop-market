#!/usr/bin/env python3
"""Traitement BATCH de réconciliation (lancé à la demande, pas en continu).

Recalcule depuis la zone `curated` (source de vérité dédupliquée) les commandes par minute et les compare aux fenêtres produites par le
STREAMING (`consumption/sales_by_minute`). Les écarts attendus sont exactement les événements arrivés APRÈS le watermark : le streaming ne
modifie plus une fenêtre close, alors que le batch les compte. Le rapport chiffre l'écart et vérifie qu'il s'explique entièrement par ces
événements tardifs. Produit aussi `consumption/orders_by_day` (agrégat quotidien recalculé, remplacé en entier à chaque exécution).

CONSOLIDATION DE LA VUE PROVISOIRE DU STOCK : `analytics.stock_levels` (écrite par le streaming) est confrontée au recalcul COMPLET depuis `curated` : clés manquantes, clés en trop, niveaux différents.
Le rapport les chiffre ; avec CONSOLIDATE_APPLY=true, le batch FAIT FOI : il insère les clés manquantes et corrige les niveaux différents (jamais de suppression : les clés en trop sont seulement signalées).

    docker compose --profile core --profile data run --rm spark-batch
"""
from __future__ import annotations

import json
import os
import sys

import psycopg
from pyspark.sql import SparkSession
from pyspark.sql import functions as F

CURATED, C_SALES, C_DAILY = "s3a://curated/events", "s3a://consumption/sales_by_minute", "s3a://consumption/orders_by_day"
LATE_MINUTES = int(os.environ.get("LATE_MINUTES", "10"))


def consolidate_stock(spark: SparkSession) -> dict:
    """Confronte la vue provisoire des niveaux de stock au recalcul complet depuis la zone de vérité ; corrige si CONSOLIDATE_APPLY=true (insertion et mise à jour seulement)."""
    levels = (spark.read.format("delta").load(CURATED).where("event_type = 'stock.movement'").groupBy("product_id", "warehouse_id")
              .agg(F.sum("quantity_delta").alias("on_hand"), F.sum("reserved_delta").alias("reserved"), F.max("occurred_at").alias("last_event_at")).collect())
    truth = {(int(r["product_id"]), int(r["warehouse_id"])): (int(r["on_hand"]), int(r["reserved"]), r["last_event_at"]) for r in levels}
    apply = os.environ.get("CONSOLIDATE_APPLY", "false").lower() == "true"
    with psycopg.connect(host=os.environ.get("PG_HOST", "postgres"), port=int(os.environ.get("PG_PORT", "5432")), dbname="reloop", user="analytics_writer",
                         password=os.environ["PG_ANALYTICS_WRITER_PASSWORD"], connect_timeout=5) as c:
        provisional = {(p, w): (oh, rs) for p, w, oh, rs in c.execute("SELECT product_id, warehouse_id, on_hand, reserved FROM stock_levels").fetchall()}
        missing = sorted(k for k in truth if k not in provisional)
        extra = sorted(k for k in provisional if k not in truth)
        different = sorted(k for k in truth if k in provisional and provisional[k] != truth[k][:2])
        corrected = 0
        if apply and (missing or different):
            with c.transaction(), c.cursor() as cur:
                cur.executemany("""INSERT INTO stock_levels (product_id, warehouse_id, on_hand, reserved, last_event_at) VALUES (%s, %s, %s, %s, %s)
                                   ON CONFLICT (product_id, warehouse_id) DO UPDATE SET on_hand = EXCLUDED.on_hand, reserved = EXCLUDED.reserved,
                                   last_event_at = EXCLUDED.last_event_at, updated_at = now()""",
                                [(p, w, truth[(p, w)][0], truth[(p, w)][1], truth[(p, w)][2]) for p, w in missing + different])
            corrected = len(missing) + len(different)
    return {"stock_keys_batch": len(truth), "stock_keys_provisional": len(provisional), "stock_missing": len(missing), "stock_extra": len(extra), "stock_different": len(different),
            "stock_corrected": corrected, "stock_mode": "apply" if apply else "report", "stock_examples": [list(k) for k in (missing + different + extra)[:5]]}


def main() -> int:
    spark = (SparkSession.builder.appName("reloop-batch-reconcile")
             .config("spark.sql.extensions", "io.delta.sql.DeltaSparkSessionExtension")
             .config("spark.sql.catalog.spark_catalog", "org.apache.spark.sql.delta.catalog.DeltaCatalog")
             .config("spark.sql.session.timeZone", "UTC").config("spark.sql.ansi.enabled", "false").config("spark.sql.shuffle.partitions", "4")
             .config("spark.hadoop.fs.s3a.endpoint", os.environ.get("S3_ENDPOINT", "http://minio:9000")).config("spark.hadoop.fs.s3a.path.style.access", "true")
             .config("spark.hadoop.fs.s3a.connection.ssl.enabled", "false").config("spark.hadoop.fs.s3a.access.key", os.environ["S3_ACCESS_KEY"])
             .config("spark.hadoop.fs.s3a.secret.key", os.environ["S3_SECRET_KEY"]).config("spark.ui.enabled", "false").getOrCreate())
    spark.sparkContext.setLogLevel("ERROR")

    orders = spark.read.format("delta").load(CURATED).where("event_type = 'order.created'")
    batch = orders.groupBy(F.date_trunc("minute", "occurred_at").alias("window_start")).agg(F.count("*").alias("orders_batch"), F.sum("total_cents").alias("value_batch"))
    stream = spark.read.format("delta").load(C_SALES).select("window_start", F.col("orders").alias("orders_stream"), F.col("revenue_cents").alias("value_stream"))
    joined = batch.join(stream, "window_start", "full_outer").na.fill(0).cache()

    total_batch = joined.agg(F.sum("orders_batch")).first()[0] or 0
    total_stream = joined.agg(F.sum("orders_stream")).first()[0] or 0
    diff = joined.where("orders_batch <> orders_stream")
    n_diff = diff.count()

    # Écart expliqué : au plus les commandes tardives de la fenêtre (ingérées plus de 10 min après `occurred_at`) ont pu être écartées par le watermark
    late_orders = orders.where(F.col("ingested_at") - F.col("occurred_at") > F.expr(f"INTERVAL {LATE_MINUTES} MINUTES"))
    late_windows = late_orders.groupBy(F.date_trunc("minute", "occurred_at").alias("window_start")).agg(F.count("*").alias("late_orders"))
    unexplained = (diff.join(late_windows, "window_start", "left").na.fill(0)
                   .where("(orders_batch - orders_stream) NOT BETWEEN 0 AND late_orders").count())  # le watermark n'écarte que certains tardifs

    daily = orders.groupBy(F.to_date("occurred_at").alias("day")).agg(F.count("*").alias("orders"), F.sum("total_cents").alias("order_value_cents"),
                                                                       F.countDistinct("customer_code").alias("customers"))
    daily.write.format("delta").mode("overwrite").option("overwriteSchema", "true").save(C_DAILY)

    report = {"orders_batch": int(total_batch), "orders_streaming": int(total_stream), "windows_compared": joined.count(), "windows_different": n_diff,
              "unexplained_by_lateness": unexplained, "days_written": daily.count()}
    report.update(consolidate_stock(spark))
    print("RAPPORT " + json.dumps(report))
    return 0 if unexplained == 0 and (report["stock_corrected"] > 0 or report["stock_missing"] + report["stock_different"] == 0) else 1


if __name__ == "__main__":
    sys.exit(main())

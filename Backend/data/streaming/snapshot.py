#!/usr/bin/env python3
"""COUCHE BATCH : instantané des niveaux de stock pour la couche rapide (contrat de consolidation, ADR-034).

Kafka ne conserve que quelques jours d'événements ; la zone `curated` (Delta) les conserve tous. Un moteur en flux (Flink) qui repartirait de Kafka seul calculerait un niveau de stock
FAUX pour toute référence ayant des mouvements plus anciens. Ce job calcule donc, depuis `curated` (dédoublonné, historique complet), le niveau de chaque (référence, entrepôt)
jusqu'à des OFFSETS DE COUPURE précis : le premier offset encore présent dans Kafka pour chaque partition. La couche rapide repart exactement de ces offsets : aucun mouvement
n'est compté deux fois, aucun n'est oublié.

  curated (offsets < coupure)  ──►  stock_snapshot + stock_snapshot_cut + stock_snapshot_meta (PostgreSQL, remplacés dans UNE transaction)

Gardes : (1) la zone `raw` doit avoir ingéré tout ce qui précède la coupure ; (2) le TRAITEMENT (curated + quarantaine) doit avoir couvert tout ce qui précède la coupure, partition par partition, y compris les
partitions vides (`curated_progress`, écrit après les écritures de chaque lot) : « raw à jour » ne prouve pas que curated a fini ; sinon aucun instantané n'est publié ; (3) `curated` est lu à une version
FIXÉE (`versionAsOf`), lue APRÈS le front de progression : un lecteur concurrent ne peut pas voir un état intermédiaire. Le manifeste (coupures, version, front, contrôles) est conservé avec l'instantané.

    docker compose --profile core --profile data --profile batch run --rm spark-snapshot
"""
from __future__ import annotations

import json
import os
import sys
import uuid

import offsets
import psycopg
from pyspark.sql import SparkSession
from pyspark.sql import functions as F

CURATED, RAW = "s3a://curated/events", "s3a://raw/events"
TOPIC_PARTITIONS = int(os.environ.get("SNAPSHOT_TOPIC_PARTITIONS", "3"))        # partitions déclarées du topic (kafka-init) : les partitions VIDES comptent aussi
TOPIC = os.environ.get("SNAPSHOT_TOPIC", "reloop.inventory.events")
KAFKA = os.environ.get("KAFKA_BOOTSTRAP", "kafka:9092")


def build_spark() -> SparkSession:
    return (SparkSession.builder.appName("reloop-stock-snapshot")
            .config("spark.sql.extensions", "io.delta.sql.DeltaSparkSessionExtension")
            .config("spark.sql.catalog.spark_catalog", "org.apache.spark.sql.delta.catalog.DeltaCatalog")
            .config("spark.sql.session.timeZone", "UTC").config("spark.sql.ansi.enabled", "false").config("spark.sql.shuffle.partitions", "4")
            .config("spark.hadoop.fs.s3a.endpoint", os.environ.get("S3_ENDPOINT", "http://minio:9000")).config("spark.hadoop.fs.s3a.path.style.access", "true")
            .config("spark.hadoop.fs.s3a.connection.ssl.enabled", "false").config("spark.hadoop.fs.s3a.access.key", os.environ["S3_ACCESS_KEY"])
            .config("spark.hadoop.fs.s3a.secret.key", os.environ["S3_SECRET_KEY"]).config("spark.ui.enabled", "false").getOrCreate())


def kafka_earliest(spark: SparkSession) -> dict[int, int]:
    """Premier offset encore présent dans Kafka, par partition (lecture bornée du topic : quelques dizaines de milliers de petits messages)."""
    df = (spark.read.format("kafka").option("kafka.bootstrap.servers", KAFKA).option("subscribe", TOPIC)
          .option("startingOffsets", "earliest").option("endingOffsets", "latest").load())
    return {int(r["partition"]): int(r["first"]) for r in df.groupBy("partition").agg(F.min("offset").alias("first")).collect()}


def main() -> int:
    spark = build_spark()
    spark.sparkContext.setLogLevel("ERROR")
    cut = kafka_earliest(spark)
    if not cut:
        print("ECHEC : le topic est vide, la coupure est inconnaissable")
        return 2
    for empty in range(TOPIC_PARTITIONS):
        cut.setdefault(empty, 0)                       # partition vide : rien avant la coupure, la couche rapide la lira depuis le début

    raw_max = {int(r["kafka_partition"]): int(r["m"]) for r in spark.read.format("delta").load(RAW).where(F.col("topic") == TOPIC)
               .groupBy("kafka_partition").agg(F.max("kafka_offset").alias("m")).collect()}
    behind = {p: (raw_max.get(p), c - 1) for p, c in cut.items() if c > 0 and raw_max.get(p, -1) < c - 1}
    if behind:
        print("ECHEC : la zone raw n'a pas ingéré tout ce qui précède la coupure (partition: dernier offset raw, requis) :", behind)
        return 3

    # Front de progression du traitement, lu AVANT la version de curated : tout ce qui précède le front a déjà été écrit, donc figure dans la dernière version.
    with psycopg.connect(host=os.environ.get("PG_HOST", "postgres"), port=int(os.environ.get("PG_PORT", "5432")), dbname="reloop", user="analytics_writer",
                         password=os.environ["PG_ANALYTICS_WRITER_PASSWORD"], connect_timeout=5) as pc:
        progress = {int(p): int(n) for p, n in pc.execute("SELECT partition_id, next_offset FROM curated_progress WHERE topic = %s", (TOPIC,)).fetchall()}
    problems = offsets.snapshot_ready({p: c for p, c in cut.items()}, progress, range(TOPIC_PARTITIONS))
    if problems:
        print("ECHEC : le traitement n'a pas couvert tout ce qui précède la coupure (aucun instantané publié) :", problems)
        return 4
    version = spark.sql(f"DESCRIBE HISTORY delta.`{CURATED}` LIMIT 1").select("version").first()[0]
    curated = spark.read.format("delta").option("versionAsOf", int(version)).load(CURATED)
    cuts = spark.createDataFrame([(p, c) for p, c in cut.items()], "kafka_partition int, cut_offset long")
    movements = curated.where((F.col("topic") == TOPIC) & (F.col("event_type") == "stock.movement")).join(F.broadcast(cuts), "kafka_partition")
    before = movements.where(F.col("kafka_offset") < F.col("cut_offset"))
    levels = (before.groupBy("product_id", "warehouse_id")
              .agg(F.sum("quantity_delta").alias("on_hand"), F.sum("reserved_delta").alias("reserved"), F.max("occurred_at").alias("last_event_at"), F.count("*").alias("n")).collect())
    events = sum(int(r["n"]) for r in levels)

    snapshot_id = uuid.uuid4().hex[:12]
    with psycopg.connect(host=os.environ.get("PG_HOST", "postgres"), port=int(os.environ.get("PG_PORT", "5432")), dbname="reloop", user="analytics_writer",
                         password=os.environ["PG_ANALYTICS_WRITER_PASSWORD"], connect_timeout=5) as c:
        with c.transaction():                          # remplacement ATOMIQUE : un lecteur voit l'ancien instantané en entier ou le nouveau en entier
            c.execute("DELETE FROM stock_snapshot")
            c.execute("DELETE FROM stock_snapshot_cut")
            c.execute("DELETE FROM stock_snapshot_meta")
            with c.cursor() as cur:
                cur.executemany("INSERT INTO stock_snapshot_cut (partition_id, next_offset) VALUES (%s, %s)", sorted(cut.items()))
                cur.executemany("INSERT INTO stock_snapshot (product_id, warehouse_id, on_hand, reserved, last_event_at) VALUES (%s, %s, %s, %s, %s)",
                                [(int(r["product_id"]), int(r["warehouse_id"]), int(r["on_hand"]), int(r["reserved"]), r["last_event_at"]) for r in levels])
            c.execute("INSERT INTO stock_snapshot_meta (id, snapshot_id, topic, curated_version, keys_count, events_in_baseline) VALUES (1, %s, %s, %s, %s, %s)",
                      (snapshot_id, TOPIC, int(version), len(levels), events))
            manifest = {"snapshot_id": snapshot_id, "topic": TOPIC, "curated_version": int(version), "cut": {str(p): o for p, o in sorted(cut.items())},
                        "processing_front": {str(p): progress.get(p, 0) for p in sorted(cut)}, "partitions_expected": TOPIC_PARTITIONS, "keys": len(levels), "events_in_baseline": events,
                        "checks": ["raw >= coupure", "traitement >= coupure (toutes partitions, vides comprises)", "lecture curated versionAsOf"]}
            c.execute("INSERT INTO stock_snapshot_manifests (snapshot_id, manifest) VALUES (%s, %s::jsonb)", (snapshot_id, json.dumps(manifest)))
    print("RAPPORT " + json.dumps({"snapshot_id": snapshot_id, "topic": TOPIC, "curated_version": int(version), "cut": {str(p): o for p, o in sorted(cut.items())},
                                   "keys": len(levels), "events_in_baseline": events}))
    return 0


if __name__ == "__main__":
    sys.exit(main())

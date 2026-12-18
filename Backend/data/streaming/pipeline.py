#!/usr/bin/env python3
"""Pipeline Spark Structured Streaming de ReLoop Market.

  Kafka (reloop.*.events) ──► raw (Delta, MinIO)            copie brute, jamais modifiée
                               └─► staging/events_valid     événements valides (avec doublons éventuels)
                               └─► staging/quarantine       événements invalides + motifs
                               └─► curated/events           déduplication par event_id (insertion si absent, idempotente)
                                    ├─► consumption/sales_by_minute, payments_by_minute   fenêtres de 1 min + watermark 10 min
                                    └─► consumption/stock_levels, alerts                  état recalculé par clé

Garanties (voir docs/architecture/data-platform.md) :
  * Kafka est lu « au moins une fois » ; chaque requête a un checkpoint persistant dans MinIO : un arrêt brutal reprend au dernier lot validé.
  * Chaque écriture est idempotente : Delta `txnAppId/txnVersion` (un lot rejoué n'est pas ajouté deux fois), insertion « si absent » par event_id,
    MERGE/upsert sur clé naturelle côté consommation et PostgreSQL. Effet observable : **exactly-once**, sans transaction distribuée.
  * Temps événementiel (occurred_at) pour les fenêtres ; watermark de 10 minutes : un événement plus tardif reste dans `curated`
    (rien n'est perdu) mais ne modifie plus les fenêtres déjà closes ; il est compté comme « tardif ».
"""
from __future__ import annotations

import logging
import os
import sys
import threading
import time
from datetime import datetime, timedelta, timezone

import psycopg
from pyspark.sql import DataFrame, SparkSession, Window
from pyspark.sql.streaming import StreamingQueryListener
from pyspark.sql import functions as F
from pyspark.sql.types import StringType

import cart_abandonment
import offsets
import pseudonym
import saturation

log = logging.getLogger("pipeline")

# Pseudonymisation dès staging (ADR-015) : la clé est lue à l'EXÉCUTION dans l'environnement, jamais intégrée au plan Spark.
PSEUDO_CODE = F.udf(pseudonym.customer_code, StringType())
PSEUDO_TEXT = F.udf(pseudonym.redact_text, StringType())
PSEUDO_AGGREGATE = F.udf(pseudonym.aggregate_code, StringType())
PSEUDO_SCALAR = F.udf(pseudonym.scalar_text, StringType())

KAFKA = os.environ.get("KAFKA_BOOTSTRAP", "kafka:9092")
TOPIC_PATTERN = os.environ.get("TOPIC_PATTERN", r"reloop\..*\.events")
S3 = {"endpoint": os.environ.get("S3_ENDPOINT", "http://minio:9000"), "key": os.environ["S3_ACCESS_KEY"], "secret": os.environ["S3_SECRET_KEY"]}
LATE_MINUTES = int(os.environ.get("LATE_MINUTES", "10"))
FUTURE_MINUTES = int(os.environ.get("FUTURE_MINUTES", "5"))
LOW_STOCK_UNITS = int(os.environ.get("LOW_STOCK_UNITS", "5"))
ORDER_SPIKE_PER_MIN = int(os.environ.get("ORDER_SPIKE_PER_MIN", "30"))
PAYMENT_FAILURE_MIN = int(os.environ.get("PAYMENT_FAILURE_MIN", "3"))
TRIGGER = os.environ.get("TRIGGER_SECONDS", "5")
# Compaction Delta : chaque micro-batch de 5 s écrit un petit fichier ; sans compaction, `curated` atteignait ~1 600 fichiers de 8 Ko et chaque lecture complète
# (déduplication, niveaux de stock) coûtait 12 à 25 s : un lot dépassait 20 à 45 s pour une cadence visée de 5 s (mesure : docs/evidence/stock-alert-probe-*.json).
COMPACT_MIN_FILES = int(os.environ.get("COMPACT_MIN_FILES", "20"))          # compacter dès que la table compte au moins ce nombre de fichiers
COMPACT_EVERY_SECONDS = int(os.environ.get("COMPACT_EVERY_SECONDS", "60"))  # période du fil de maintenance (tables en ajout seul)
CART_SLOW_SECONDS = float(os.environ.get("CART_SLOW_SECONDS", "5"))        # une évaluation plus longue est journalisée
CART_EVERY_SECONDS = int(os.environ.get("CART_EVERY_SECONDS", "30"))        # période de l'évaluation des paniers abandonnés (ADR-039)

RAW = "s3a://raw/events"
STG_VALID = "s3a://staging/events_valid"
STG_QUAR = "s3a://staging/quarantine"
CURATED = "s3a://curated/events"
C_SALES = "s3a://consumption/sales_by_minute"
C_PAY = "s3a://consumption/payments_by_minute"
C_STOCK = "s3a://consumption/stock_levels"
C_ALERTS = "s3a://consumption/alerts"
CKPT = {"raw": "s3a://raw/_checkpoints/raw_events", "process": "s3a://staging/_checkpoints/process",
        "windows": "s3a://consumption/_checkpoints/windows", "stock": "s3a://consumption/_checkpoints/stock"}

EVENT_TYPES = ["order.created", "order.cancelled", "reservation.created", "stock.movement", "payment.succeeded", "payment.declined", "payment.refunded",
               "unit.received", "unit.quality_checked", "unit.reserved", "unit.released", "unit.installed",
               "repair.requested", "repair.matched", "repair.accepted", "repair.completed", "repair.cancelled", "cart.updated"]
UUID_RE = r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
ISO_RE = r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?(Z|[+-]\d{2}:\d{2})$"
UINT, SINT = r"^[0-9]+$", r"^-?[0-9]+$"
UUID_FIELD = UUID_RE
PAYLOAD_RULES = {  # champs obligatoires du payload et leur forme, par type (contrat Backend/contracts/events/envelope.v1.json)
    "order.created": {"order_id": UINT, "customer_id": UINT, "total_cents": UINT},
    "order.cancelled": {"order_id": UINT, "customer_id": UINT, "total_cents": UINT},
    "reservation.created": {"order_id": UINT},
    "stock.movement": {"product_id": UINT, "warehouse_id": UINT, "quantity_delta": SINT, "reserved_delta": SINT},
    "payment.succeeded": {"order_id": UINT, "amount_cents": UINT},
    "payment.declined": {"order_id": UINT, "amount_cents": UINT},
    "payment.refunded": {"order_id": UINT, "amount_cents": UINT},
    "unit.received": {"unit_id": UUID_FIELD, "product_id": UINT}, "unit.quality_checked": {"unit_id": UUID_FIELD, "product_id": UINT},
    "unit.reserved": {"unit_id": UUID_FIELD, "repair_id": UUID_FIELD}, "unit.released": {"unit_id": UUID_FIELD, "product_id": UINT},
    "unit.installed": {"unit_id": UUID_FIELD, "repair_id": UUID_FIELD},
    "repair.requested": {"repair_id": UUID_FIELD}, "repair.matched": {"repair_id": UUID_FIELD}, "repair.accepted": {"repair_id": UUID_FIELD},
    "repair.completed": {"repair_id": UUID_FIELD}, "repair.cancelled": {"repair_id": UUID_FIELD},
    "cart.updated": {"customer_id": UINT, "items_count": UINT},          # ADR-039 : items_count = 0 quand le client vide son panier
}

TYPED_COLS = ("event_id STRING, event_type STRING, schema_version INT, occurred_at TIMESTAMP, aggregate_id STRING, correlation_id STRING, "
              "payload STRING, synthetic BOOLEAN, order_id BIGINT, customer_code STRING, total_cents BIGINT, amount_cents BIGINT, items_count INT, "
              "product_id INT, warehouse_id BIGINT, quantity_delta INT, reserved_delta INT, movement_type STRING, "
              "topic STRING, kafka_partition INT, kafka_offset BIGINT, ingested_at TIMESTAMP, is_late BOOLEAN")
DDL = {
    RAW: "topic STRING, kafka_partition INT, kafka_offset BIGINT, kafka_ts TIMESTAMP, key STRING, value STRING, ingested_at TIMESTAMP, ingest_date DATE",
    STG_VALID: TYPED_COLS + ", batch_id BIGINT",
    STG_QUAR: "value STRING, reasons ARRAY<STRING>, topic STRING, kafka_partition INT, kafka_offset BIGINT, ingested_at TIMESTAMP, "
              "quarantined_at TIMESTAMP, batch_id BIGINT",
    CURATED: TYPED_COLS,
    C_SALES: "window_start TIMESTAMP, orders BIGINT, revenue_cents BIGINT, items BIGINT",
    C_PAY: "window_start TIMESTAMP, succeeded BIGINT, declined BIGINT, succeeded_cents BIGINT",
    C_STOCK: "product_id INT, warehouse_id BIGINT, on_hand BIGINT, reserved BIGINT, last_event_at TIMESTAMP",
    C_ALERTS: "alert_key STRING, alert_type STRING, severity STRING, subject STRING, message STRING, raised_at TIMESTAMP, active BOOLEAN",
}
PARTITIONED = {RAW: "ingest_date"}


# ----------------------------------------------------------------------------------------------------------------
# PostgreSQL (schéma analytics) : upserts idempotents par clé naturelle, rôle analytics_writer.
# ----------------------------------------------------------------------------------------------------------------
def pg() -> psycopg.Connection:
    return psycopg.connect(host=os.environ.get("PG_HOST", "postgres"), port=int(os.environ.get("PG_PORT", "5432")), dbname="reloop",
                           user="analytics_writer", password=os.environ["PG_ANALYTICS_WRITER_PASSWORD"], connect_timeout=5)


def record_status(pipeline: str, batch_id: int, last_event: datetime | None, valid=0, invalid=0, duplicate=0, late=0) -> None:
    """Compteurs cumulés ; la garde `last_batch_id <` rend l'opération idempotente si un lot est rejoué."""
    with pg() as c:
        c.execute("""
            INSERT INTO pipeline_status (pipeline, last_batch_id, last_event_time, events_valid, events_invalid, events_duplicate, events_late)
            VALUES (%(p)s, %(b)s, %(t)s, %(v)s, %(i)s, %(d)s, %(l)s)
            ON CONFLICT (pipeline) DO UPDATE SET
              last_batch_id = EXCLUDED.last_batch_id, processed_at = now(),
              last_event_time = GREATEST(pipeline_status.last_event_time, EXCLUDED.last_event_time),
              events_valid = pipeline_status.events_valid + EXCLUDED.events_valid,
              events_invalid = pipeline_status.events_invalid + EXCLUDED.events_invalid,
              events_duplicate = pipeline_status.events_duplicate + EXCLUDED.events_duplicate,
              events_late = pipeline_status.events_late + EXCLUDED.events_late
            WHERE pipeline_status.last_batch_id < EXCLUDED.last_batch_id""",
                  {"p": pipeline, "b": batch_id, "t": last_event, "v": valid, "i": invalid, "d": duplicate, "l": late})


QUERY_TO_PIPELINE = {"raw_events": "raw", "process_events": "process", "windows_1m": "windows", "stock_levels": "stock"}


class Heartbeat(StreamingQueryListener):
    """Signe de vie à chaque déclenchement (lot avec données OU lot vide) : sans trafic, `processed_at` vieillit mais le pipeline reste vivant."""

    def __init__(self) -> None:
        super().__init__()
        self.names: dict[str, str] = {}  # identifiant de requête -> nom (les évènements « idle » ne portent que l'identifiant)

    def _beat(self, name) -> None:
        pipeline = QUERY_TO_PIPELINE.get(name or "")
        if not pipeline:
            return
        try:
            with pg() as c:
                c.execute("""INSERT INTO pipeline_status (pipeline, last_batch_id, heartbeat_at) VALUES (%s, -1, now())
                             ON CONFLICT (pipeline) DO UPDATE SET heartbeat_at = now()""", (pipeline,))
        except Exception as e:  # noqa: BLE001 : un signe de vie manqué ne doit jamais arrêter le pipeline
            log.warning("signe de vie non enregistré (%s) : %s", pipeline, type(e).__name__)

    def onQueryStarted(self, event) -> None:
        self.names[str(event.id)] = event.name
        self._beat(event.name)

    def onQueryProgress(self, event) -> None:
        self.names[str(event.progress.id)] = event.progress.name
        self._beat(event.progress.name)

    def onQueryIdle(self, event) -> None:
        self._beat(self.names.get(str(event.id)))

    def onQueryTerminated(self, event) -> None:
        pass


def upsert_alert(c: psycopg.Connection, key: str, kind: str, severity: str, subject: str, message: str, raised_at: datetime) -> None:
    """Écrit l'alerte par le point d'entrée UNIQUE `write_alert` (ADR-034) : la base route vers `alerts` si Spark est propriétaire de la règle, vers `alerts_shadow` sinon."""
    c.execute("SELECT write_alert('SPARK', %s, %s, %s, %s, %s, %s, TRUE)", (key, kind, severity, subject, message, raised_at))


def resolve_alert(c: psycopg.Connection, key: str, kind: str) -> None:
    """La condition a disparu : résolution par le même point d'entrée (jamais de création d'une alerte déjà résolue)."""
    c.execute("SELECT write_alert('SPARK', %s, %s, 'INFO', NULL, 'condition disparue', now(), FALSE)", (key, kind))


# ----------------------------------------------------------------------------------------------------------------
# Delta : création des tables et MERGE (consommation)
# ----------------------------------------------------------------------------------------------------------------
def init_tables(spark: SparkSession) -> None:
    for path, cols in DDL.items():
        part = f" PARTITIONED BY ({PARTITIONED[path]})" if path in PARTITIONED else ""
        spark.sql(f"CREATE TABLE IF NOT EXISTS delta.`{path}` ({cols}) USING delta{part}")


def compact(spark: SparkSession, path: str) -> None:
    """OPTIMIZE (regroupe les petits fichiers) si la table en compte au moins COMPACT_MIN_FILES. Ne supprime AUCUN fichier physique (pas de VACUUM) et ne change aucune donnée
    (`dataChange = false` : les lecteurs en flux ignorent ce commit). Jamais bloquant : une compaction qui échoue est journalisée, le pipeline continue."""
    try:
        n = spark.sql(f"DESCRIBE DETAIL delta.`{path}`").select("numFiles").first()[0]
        if n < COMPACT_MIN_FILES:
            return
        t0 = time.time()
        m = spark.sql(f"OPTIMIZE delta.`{path}`").select("metrics.numFilesRemoved", "metrics.numFilesAdded").first()
        log.info("compaction %s : %d fichiers -> %d en %.1f s", path, m[0], m[1], time.time() - t0)
    except Exception as e:  # noqa: BLE001
        log.warning("compaction de %s ignorée (%s : %s)", path, type(e).__name__, str(e)[:160])


_last_compact: dict[str, float] = {}


def compact_if_due(spark: SparkSession, *paths: str) -> None:
    """Compaction « à la demande » depuis un lot : au plus une tentative par table et par COMPACT_EVERY_SECONDS (la mesure du nombre de fichiers a elle-même un coût)."""
    for path in paths:
        if time.time() - _last_compact.get(path, 0.0) >= COMPACT_EVERY_SECONDS:
            _last_compact[path] = time.time()
            compact(spark, path)


def maintenance(spark: SparkSession) -> None:
    """Fil de maintenance : compacte les tables alimentées en AJOUT SEUL (raw, staging, curated) : une compaction concurrente d'un ajout ne provoque aucun conflit Delta.
    Les tables mises à jour par MERGE sont compactées dans leur propre lot, juste après leur MERGE (`compact_if_due` dans `stock_batch` et `windows_batch`), pour ne jamais croiser un MERGE."""
    while True:
        for path in (CURATED, STG_VALID, STG_QUAR, RAW):
            compact(spark, path)
        time.sleep(COMPACT_EVERY_SECONDS)


def evaluate_carts(spark: SparkSession) -> dict:
    """Paniers abandonnés (ADR-039) : le dernier panier de chaque client, comparé à sa dernière commande, relu dans `curated` (source de vérité dédupliquée).
    L'attente de 30 minutes est mesurée à l'horloge du pipeline : une fenêtre de session Spark ne se fermerait que lorsqu'un événement plus récent ferait avancer
    le watermark, et une boutique calme ne signalerait jamais son dernier panier. Les alertes passent par le point d'entrée unique `write_alert`."""
    started = time.monotonic()
    now = int(time.time())
    horizon = f"current_timestamp() - INTERVAL {cart_abandonment.HORIZON_HOURS} HOURS"
    ev = (spark.read.format("delta").load(CURATED)
          .where(F.col("event_type").isin("cart.updated", "order.created") & F.col("customer_code").isNotNull() & F.expr(f"occurred_at >= {horizon}")))
    last = Window.partitionBy("customer_code").orderBy(F.col("occurred_at").desc(), F.col("kafka_offset").desc())
    carts = (ev.where("event_type = 'cart.updated'").withColumn("rn", F.row_number().over(last)).where("rn = 1")
             .select("customer_code", F.unix_timestamp("occurred_at").alias("cart_at"), F.coalesce("items_count", F.lit(0)).alias("items")))
    orders = ev.where("event_type = 'order.created'").groupBy("customer_code").agg(F.max(F.unix_timestamp("occurred_at")).alias("order_at"))
    found = cart_abandonment.decide([cart_abandonment.Cart(r.customer_code, int(r.cart_at), int(r.items), None if r.order_at is None else int(r.order_at))
                                     for r in carts.join(orders, "customer_code", "left").collect()], now)
    opened = resolved = 0
    with pg() as c:
        active = {k for (k,) in c.execute("SELECT alert_key FROM alerts WHERE alert_type = %s AND active", (cart_abandonment.ALERT_TYPE,)).fetchall()}
        for key, cart in found.items():
            if key in active:         # déjà signalé : ne PAS réécrire (chaque réécriture d'une alerte active ajouterait une « occurrence » à l'incident, toutes les 30 s)
                continue
            upsert_alert(c, key, cart_abandonment.ALERT_TYPE, "WARNING", cart.customer_code, cart_abandonment.message(cart),
                         datetime.fromtimestamp(cart_abandonment.raised_at(cart), tz=timezone.utc))
            opened += 1
        for key in active - found.keys():     # commande passée, panier vidé ou modifié, ou panier sorti de l'horizon : la condition a disparu
            resolve_alert(c, key, cart_abandonment.ALERT_TYPE)
            resolved += 1
    return {"abandoned": len(found), "alerts_opened": opened, "alerts_resolved": resolved, "seconds": round(time.monotonic() - started, 2)}


def cart_watch(spark: SparkSession) -> None:
    """Fil d'évaluation des paniers abandonnés : une erreur (base, lac) est journalisée et l'évaluation reprend au tour suivant, sans arrêter le pipeline."""
    cycles = 0
    while True:
        try:
            result = evaluate_carts(spark)
            cycles += 1
            # le coût est MESURÉ, pas supposé : chaque évaluation relit `curated` (lac) ; une ligne par changement, par évaluation lente ou toutes les 20 évaluations
            if result["alerts_opened"] or result["alerts_resolved"] or result["seconds"] >= CART_SLOW_SECONDS or cycles % 20 == 1:
                log.info("paniers abandonnés : %s (évaluation %d, période %d s)", result, cycles, CART_EVERY_SECONDS)
        except Exception:      # noqa: BLE001 : ne jamais tuer le fil
            log.exception("évaluation des paniers abandonnés impossible, nouvel essai dans %d s", CART_EVERY_SECONDS)
        time.sleep(CART_EVERY_SECONDS)


def merge_into(spark: SparkSession, df: DataFrame, path: str, keys: list[str]) -> None:
    df.createOrReplaceTempView("merge_src")
    cond = " AND ".join(f"t.{k} = s.{k}" for k in keys)
    spark.sql(f"MERGE INTO delta.`{path}` t USING merge_src s ON {cond} WHEN MATCHED THEN UPDATE SET * WHEN NOT MATCHED THEN INSERT *")


STRICT_OFFSETS = os.environ.get("PIPELINE_STRICT_OFFSETS", "true").lower() == "true"       # défaut : un trou d'offsets ARRÊTE le pipeline
ACCEPT_OFFSET_LOSS = os.environ.get("PIPELINE_ACCEPT_OFFSET_LOSS", "false").lower() == "true"   # acceptation EXPLICITE d'une perte (tracée dans ingest_gaps)
GENERATION = os.environ.get("PIPELINE_CHECKPOINT_GENERATION", "").strip()                # à incrémenter à chaque reset de checkpoint (voir le runbook)


def txn_app(name: str) -> str:
    """Identifiant d'application Delta. Un checkpoint neuf repart au lot 0 : avec l'identifiant d'avant, Delta ignorerait les écritures des lots déjà vus. La génération change l'identifiant."""
    return f"{name}_g{GENERATION}" if GENERATION else name


def check_generation(spark: SparkSession) -> None:
    """Refuse de démarrer si le checkpoint a disparu alors que les tables existent et que la génération n'a pas changé (écritures silencieusement ignorées sinon)."""
    from delta.tables import DeltaTable
    fs = spark._jvm.org.apache.hadoop.fs.Path(CKPT["raw"]).getFileSystem(spark._jsc.hadoopConfiguration())
    ckpt_present = fs.exists(spark._jvm.org.apache.hadoop.fs.Path(CKPT["raw"]))
    with pg() as c:
        row = c.execute("SELECT generation FROM pipeline_generation WHERE id = 1").fetchone()
        stored = row[0] if row else None
        if stored is not None and stored == GENERATION and not ckpt_present and DeltaTable.isDeltaTable(spark, RAW):
            raise RuntimeError("checkpoint absent alors que la zone raw existe et que PIPELINE_CHECKPOINT_GENERATION n'a pas changé (%r) : "
                               "les lots rejoués seraient ignorés par Delta. Incrémentez la génération (runbook « reset de checkpoint ») avant de redémarrer." % GENERATION)
        c.execute("INSERT INTO pipeline_generation (id, generation) VALUES (1, %s) ON CONFLICT (id) DO UPDATE SET generation = EXCLUDED.generation, started_at = now()", (GENERATION,))


def backfill_front(spark: SparkSession) -> None:
    """Première mise en service du front de progression sur un lac existant : pour chaque partition sans ligne, prudemment, dernier offset présent dans `curated` + 1 (jamais plus que ce qui est écrit).
    Les partitions qui n'ont aucun message dans `curated` ne reçoivent rien : le snapshot attendra leur premier lot. Aucune ligne existante n'est modifiée."""
    from delta.tables import DeltaTable
    if not DeltaTable.isDeltaTable(spark, CURATED):
        return
    rows = spark.read.format("delta").load(CURATED).groupBy("topic", "kafka_partition").agg(F.max("kafka_offset").alias("m")).collect()
    with pg() as c:
        for r in rows:
            c.execute("INSERT INTO curated_progress (topic, partition_id, next_offset) VALUES (%s, %s, %s) ON CONFLICT (topic, partition_id) DO NOTHING", (r.topic, r.kafka_partition, r.m + 1))


def declare_gaps(stats: list[dict]) -> None:
    """Trous d'offsets : enregistrés dans ingest_gaps ; strict (défaut) => arrêt, sinon seulement si l'opérateur a accepté la perte."""
    with pg() as c:
        known = {(t, p): n for t, p, n in c.execute("SELECT topic, partition_id, next_offset FROM ingest_offsets").fetchall()}
    gaps = offsets.detect_gaps(stats, known)
    if not gaps:
        return
    with pg() as c:
        for g in gaps:
            c.execute("INSERT INTO ingest_gaps (topic, partition_id, expected_offset, first_available, lost_messages, accepted, note) VALUES (%s, %s, %s, %s, %s, %s, %s)",
                      (g["topic"], g["partition"], g["expected"], g["first_available"], g["lost"], ACCEPT_OFFSET_LOSS,
                       "perte acceptée explicitement" if ACCEPT_OFFSET_LOSS else "pipeline arrêté (mode strict)"))
    log.error("TROU D'OFFSETS KAFKA : %s", gaps)
    if not ACCEPT_OFFSET_LOSS:
        raise offsets.OffsetGapError(f"{sum(g['lost'] for g in gaps)} message(s) supprimé(s) par Kafka avant lecture : {gaps}")


def raw_batch(df: DataFrame, batch_id: int) -> None:
    """Zone raw : copie brute (partitionnée par date d'ingestion), écriture idempotente ; puis offsets ingérés par partition (métrique de retard)."""
    stats = [{"topic": r.topic, "partition": r.kafka_partition, "first": r.first, "last": r.last, "count": r.n}
             for r in df.groupBy("topic", "kafka_partition").agg(F.min("kafka_offset").alias("first"), F.max("kafka_offset").alias("last"), F.count("*").alias("n")).collect()]
    declare_gaps(stats)                                  # un trou n'est jamais sauté en silence (strict : exception AVANT l'écriture du lot)
    df.write.format("delta").mode("append").partitionBy("ingest_date").option("txnAppId", txn_app("pipeline_raw")).option("txnVersion", batch_id).save(RAW)
    offsets = df.groupBy("topic", "kafka_partition").agg(F.max("kafka_offset").alias("m")).collect()
    if offsets:
        with pg() as c:
            for r in offsets:
                c.execute("""INSERT INTO ingest_offsets (topic, partition_id, next_offset) VALUES (%s, %s, %s)
                             ON CONFLICT (topic, partition_id) DO UPDATE SET next_offset = GREATEST(ingest_offsets.next_offset, EXCLUDED.next_offset),
                             updated_at = now()""", (r.topic, r.kafka_partition, r.m + 1))


# ----------------------------------------------------------------------------------------------------------------
# Étape 2 : validation, quarantaine, déduplication
# ----------------------------------------------------------------------------------------------------------------
def parse_and_validate(raw: DataFrame) -> DataFrame:
    j = lambda p: F.get_json_object(F.col("value"), p)  # noqa: E731  (null si le JSON est invalide)
    d = (raw.withColumn("e_id", j("$.event_id")).withColumn("e_type", j("$.event_type")).withColumn("e_ver", j("$.schema_version"))
            .withColumn("e_at", j("$.occurred_at")).withColumn("e_agg", j("$.aggregate_id")).withColumn("e_corr", j("$.correlation_id"))
            .withColumn("e_pay", j("$.payload")).withColumn("e_json", j("$")))
    occurred = F.to_timestamp(F.col("e_at"))
    now = F.current_timestamp()
    checks = [
        F.when(F.col("e_json").isNull(), F.lit("JSON_INVALIDE")),
        F.when(F.col("e_json").isNotNull() & ~F.coalesce(F.col("e_id").rlike(UUID_RE), F.lit(False)), F.lit("EVENT_ID_INVALIDE")),
        F.when(F.col("e_json").isNotNull() & ~F.coalesce(F.col("e_type").isin(*EVENT_TYPES), F.lit(False)), F.lit("EVENT_TYPE_INCONNU")),
        F.when(F.col("e_json").isNotNull() & ~F.coalesce(F.col("e_ver").rlike(r"^[1-9][0-9]*$"), F.lit(False)), F.lit("SCHEMA_VERSION_INVALIDE")),
        F.when(F.col("e_json").isNotNull() & (~F.coalesce(F.col("e_at").rlike(ISO_RE), F.lit(False)) | occurred.isNull()), F.lit("OCCURRED_AT_INVALIDE")),
        F.when(occurred.isNotNull() & (occurred > now + F.expr(f"INTERVAL {FUTURE_MINUTES} MINUTES")), F.lit("OCCURRED_AT_DANS_LE_FUTUR")),
        F.when(F.col("e_json").isNotNull() & (F.trim(F.coalesce(F.col("e_agg"), F.lit(""))) == ""), F.lit("AGGREGATE_ID_MANQUANT")),
        F.when(F.col("e_json").isNotNull() & (F.trim(F.coalesce(F.col("e_corr"), F.lit(""))) == ""), F.lit("CORRELATION_ID_MANQUANT")),
        F.when(F.col("e_json").isNotNull() & ~F.coalesce(F.col("e_pay").startswith("{"), F.lit(False)), F.lit("PAYLOAD_INVALIDE")),
    ]
    for etype, fields in PAYLOAD_RULES.items():
        for field, rx in fields.items():
            checks.append(F.when((F.col("e_type") == etype) & F.col("e_pay").startswith("{")
                                 & ~F.coalesce(F.get_json_object(F.col("e_pay"), f"$.{field}").rlike(rx), F.lit(False)), F.lit(f"PAYLOAD_{field.upper()}_INVALIDE")))
    return d.withColumn("reasons", F.array_compact(F.array(*checks))).withColumn("occurred", occurred)


def typed(valid: DataFrame) -> DataFrame:
    p = lambda f: F.get_json_object(F.col("e_pay"), f"$.{f}")  # noqa: E731
    return valid.select(
        F.col("e_id").alias("event_id"), F.col("e_type").alias("event_type"), F.col("e_ver").cast("int").alias("schema_version"),
        F.col("occurred").alias("occurred_at"), PSEUDO_AGGREGATE(F.col("e_type"), F.col("e_agg")).alias("aggregate_id"), PSEUDO_SCALAR(F.col("e_corr")).alias("correlation_id"),
        PSEUDO_TEXT(F.col("e_pay")).alias("payload"), F.coalesce(p("synthetic") == "true", F.lit(False)).alias("synthetic"),
        p("order_id").cast("bigint").alias("order_id"), PSEUDO_CODE(p("customer_id")).alias("customer_code"),
        p("total_cents").cast("bigint").alias("total_cents"), p("amount_cents").cast("bigint").alias("amount_cents"),
        F.when(F.col("e_type") == "order.created", F.json_array_length(p("items"))).when(F.col("e_type") == "cart.updated", p("items_count")).cast("int").alias("items_count"),
        p("product_id").cast("int").alias("product_id"), p("warehouse_id").cast("bigint").alias("warehouse_id"),
        p("quantity_delta").cast("int").alias("quantity_delta"), p("reserved_delta").cast("int").alias("reserved_delta"),
        p("movement_type").alias("movement_type"),
        "topic", "kafka_partition", "kafka_offset", "ingested_at",
        (F.col("ingested_at") - F.col("occurred") > F.expr(f"INTERVAL {LATE_MINUTES} MINUTES")).alias("is_late"))


def advance_front(parsed: DataFrame) -> None:
    """Front de progression du traitement par (topic, partition) : monotone (GREATEST), donc idempotent. Le snapshot de stock l'exige avant de publier."""
    rows = parsed.groupBy("topic", "kafka_partition").agg(F.max("kafka_offset").alias("m")).collect()
    if rows:
        with pg() as c:
            for r in rows:
                c.execute("""INSERT INTO curated_progress (topic, partition_id, next_offset) VALUES (%s, %s, %s)
                             ON CONFLICT (topic, partition_id) DO UPDATE SET next_offset = GREATEST(curated_progress.next_offset, EXCLUDED.next_offset), updated_at = now()""",
                          (r.topic, r.kafka_partition, r.m + 1))


def process_batch(raw: DataFrame, batch_id: int) -> None:
    spark = raw.sparkSession
    app = txn_app("pipeline_process")
    parsed = parse_and_validate(raw).cache()
    valid = typed(parsed.where(F.size("reasons") == 0)).cache()
    invalid = parsed.where(F.size("reasons") > 0).select(
        PSEUDO_TEXT(F.col("value")).alias("value"), "reasons", "topic", "kafka_partition", "kafka_offset", "ingested_at", F.current_timestamp().alias("quarantined_at"), F.lit(batch_id).cast("bigint").alias("batch_id"))

    n_invalid = invalid.count()

    # Même event_id, contenus contradictoires : le premier arrivé fait foi, les suivants vont en QUARANTAINE (EVENT_ID_CONFLIT) et PAS dans `events_valid` :
    # chaque message de raw est classé dans UNE zone (valide ou quarantaine), jamais dans les deux. Un doublon identique est écarté et compté.
    # Les conflits sont donc calculés AVANT toute écriture du lot.
    sig = lambda df, suffix="": F.sha2(F.concat_ws("|", F.col("event_type"), F.col("aggregate_id"), F.col("occurred_at").cast("string"), F.col("payload")), 256).alias("sig" + suffix)  # noqa: E731
    ranked = valid.withColumn("rn", F.row_number().over(Window.partitionBy("event_id").orderBy("kafka_partition", "kafka_offset"))).withColumn("sig", sig(valid)).cache()
    first = ranked.where("rn = 1")
    existing_full = spark.read.format("delta").load(CURATED).select("event_id", "event_type", "aggregate_id", "occurred_at", "payload")
    existing = existing_full.select("event_id")
    clash_in_batch = ranked.where("rn > 1").join(first.select("event_id", F.col("sig").alias("first_sig")), "event_id").where("sig != first_sig").select("topic", "kafka_partition", "kafka_offset", "event_id")
    # Contre `curated` : on ne relit le contenu (charge utile) que des lignes dont l'event_id figure DÉJÀ dans curated (rejeux, doublons : peu nombreux). Relire et hacher toute la table à chaque lot
    # (première version) faisait passer un lot de quelques secondes à plus d'une minute et demie quand curated grossit : le pipeline paraissait « arrêté ou bloqué ».
    known = [r["event_id"] for r in first.select("event_id").join(existing, "event_id").limit(2000).collect()]
    if known:
        sub = existing_full.where(F.col("event_id").isin(known))
        clash_vs_curated = first.join(sub.select("event_id", sig(sub, "_e")), "event_id").where("sig != sig_e").select("topic", "kafka_partition", "kafka_offset", "event_id")
        clashes = clash_in_batch.unionByName(clash_vs_curated).cache()
    else:
        clashes = clash_in_batch.cache()
    n_clash = clashes.count()
    positions = ["topic", "kafka_partition", "kafka_offset"]
    valid_ok = valid.join(clashes.select(*positions), positions, "left_anti").cache()
    n_valid = valid_ok.count()

    (valid_ok.withColumn("batch_id", F.lit(batch_id).cast("bigint")).write.format("delta").mode("append")
        .option("txnAppId", f"{app}_valid").option("txnVersion", batch_id).save(STG_VALID))
    if n_invalid:
        invalid.write.format("delta").mode("append").option("txnAppId", f"{app}_quarantine").option("txnVersion", batch_id).save(STG_QUAR)
    if n_clash:
        conflict_rows = (clashes.join(parsed.select(*positions, "value", "ingested_at"), positions)
                         .select(PSEUDO_TEXT(F.col("value")).alias("value"), F.array(F.lit("EVENT_ID_CONFLIT")).alias("reasons"), *positions, "ingested_at",
                                 F.current_timestamp().alias("quarantined_at"), F.lit(batch_id).cast("bigint").alias("batch_id")))
        conflict_rows.write.format("delta").mode("append").option("txnAppId", f"{app}_conflict").option("txnVersion", batch_id).save(STG_QUAR)
        log.error("lot %d : %d événement(s) à event_id déjà connu mais au contenu DIFFÉRENT, envoyés en quarantaine (EVENT_ID_CONFLIT)", batch_id, n_clash)
    in_batch = first.join(clashes.select("topic", "kafka_partition", "kafka_offset"), ["topic", "kafka_partition", "kafka_offset"], "left_anti").drop("rn", "sig")
    fresh = in_batch.join(existing, "event_id", "left_anti").cache()
    n_new = fresh.count()
    n_dup = n_valid - n_new
    late = fresh.where("is_late").count()
    if n_new:
        fresh.write.format("delta").mode("append").option("txnAppId", f"{app}_curated").option("txnVersion", batch_id).save(CURATED)
    last = valid.agg(F.max("occurred_at")).first()[0]
    record_status("process", batch_id, last, valid=n_new, invalid=n_invalid + n_clash, duplicate=n_dup, late=late)
    advance_front(parsed)                                # APRÈS toutes les écritures du lot : tout ce qui précède est classé et écrit
    log.info("lot %d : %d lus, %d valides (%d nouveaux, %d doublons, %d tardifs), %d invalides, %d en conflit", batch_id, n_valid + n_invalid + n_clash, n_valid, n_new, n_dup, late, n_invalid, n_clash)
    parsed.unpersist(); valid.unpersist(); valid_ok.unpersist(); fresh.unpersist(); ranked.unpersist(); clashes.unpersist()


# ----------------------------------------------------------------------------------------------------------------
# Étape 3 : agrégats fenêtrés (état + watermark) et niveaux de stock
# ----------------------------------------------------------------------------------------------------------------
def windows_batch(df: DataFrame, batch_id: int) -> None:
    rows = df.select(F.col("w.start").alias("window_start"), "orders", "revenue_cents", "items", "succeeded", "declined", "succeeded_cents").collect()
    if not rows:
        return
    sales = df.select(F.col("w.start").alias("window_start"), "orders", "revenue_cents", "items").where("orders > 0")
    pay = df.select(F.col("w.start").alias("window_start"), "succeeded", "declined", "succeeded_cents").where("succeeded + declined > 0")
    merge_into(df.sparkSession, sales, C_SALES, ["window_start"])
    merge_into(df.sparkSession, pay, C_PAY, ["window_start"])
    newest = max(r.window_start for r in rows)
    with pg() as c:
        for r in rows:
            if r.orders:
                c.execute("""INSERT INTO sales_by_minute (window_start, orders, revenue_cents, items) VALUES (%s, %s, %s, %s)
                             ON CONFLICT (window_start) DO UPDATE SET orders = EXCLUDED.orders, revenue_cents = EXCLUDED.revenue_cents,
                             items = EXCLUDED.items, updated_at = now()""", (r.window_start, r.orders, r.revenue_cents or 0, r.items or 0))
            if r.succeeded + r.declined:
                c.execute("""INSERT INTO payments_by_minute (window_start, succeeded, declined, succeeded_cents) VALUES (%s, %s, %s, %s)
                             ON CONFLICT (window_start) DO UPDATE SET succeeded = EXCLUDED.succeeded, declined = EXCLUDED.declined,
                             succeeded_cents = EXCLUDED.succeeded_cents, updated_at = now()""", (r.window_start, r.succeeded, r.declined, r.succeeded_cents or 0))
            stamp = r.window_start.strftime("%Y-%m-%dT%H:%M")
            if r.orders >= ORDER_SPIKE_PER_MIN:
                upsert_alert(c, f"ORDER_SPIKE:{stamp}", "ORDER_SPIKE", "WARNING", stamp,
                             f"Pic de commandes : {r.orders} commandes dans la minute {stamp} UTC (seuil {ORDER_SPIKE_PER_MIN}).", r.window_start)
            if r.declined >= PAYMENT_FAILURE_MIN and r.declined >= r.succeeded:
                upsert_alert(c, f"PAYMENT_FAILURE:{stamp}", "PAYMENT_FAILURE", "CRITICAL", stamp,
                             f"Paiements refusés : {r.declined} refus pour {r.succeeded} acceptations dans la minute {stamp} UTC.", r.window_start)
        # une alerte de fenêtre s'éteint 30 minutes (temps événementiel) après son déclenchement
        # (uniquement pour les règles dont Spark est propriétaire ; sinon c'est son résultat « shadow » qui s'éteint)
        c.execute("""UPDATE alerts SET active = FALSE WHERE alert_type IN ('ORDER_SPIKE','PAYMENT_FAILURE') AND active AND raised_at < %s
                     AND alert_type IN (SELECT alert_type FROM alert_rule_engines WHERE owner_engine = 'SPARK')""", (newest - timedelta(minutes=30),))
        c.execute("""UPDATE alerts_shadow SET active = FALSE WHERE engine = 'SPARK' AND alert_type IN ('ORDER_SPIKE','PAYMENT_FAILURE') AND active AND raised_at < %s""",
                  (newest - timedelta(minutes=30),))
    record_status("windows", batch_id, newest)
    compact_if_due(df.sparkSession, C_SALES, C_PAY)


def apply_warehouse_state(c: psycopg.Connection, warehouse_id: int, capacity: int, used: int, at: datetime) -> tuple[str, bool] | None:
    """Retient l'état de l'entrepôt porté par l'événement (MONOTONE : un événement plus ancien que l'état déjà retenu n'écrase rien) puis écrit l'alerte de saturation par le point d'entrée
    unique `write_alert`. Retourne (clé d'alerte, saturé) ou None si l'événement est périmé."""
    row = c.execute("""INSERT INTO warehouse_status (warehouse_id, capacity_units, used_units, event_at) VALUES (%s, %s, %s, %s)
                       ON CONFLICT (warehouse_id) DO UPDATE SET capacity_units = EXCLUDED.capacity_units, used_units = EXCLUDED.used_units, event_at = EXCLUDED.event_at, updated_at = now()
                       WHERE warehouse_status.event_at <= EXCLUDED.event_at
                       RETURNING saturated""", (warehouse_id, capacity, used, at)).fetchone()
    if row is None:
        return None
    key = saturation.alert_key(warehouse_id)
    if row[0]:
        upsert_alert(c, key, saturation.ALERT_TYPE, saturation.severity(used, capacity), str(warehouse_id), saturation.message(warehouse_id, used, capacity), at)
    else:
        resolve_alert(c, key, saturation.ALERT_TYPE)
    return key, bool(row[0])


def stock_batch(df: DataFrame, batch_id: int) -> None:
    spark = df.sparkSession
    keys = df.where("event_type = 'stock.movement'").select("product_id", "warehouse_id").distinct()
    if keys.isEmpty():
        return
    levels = (spark.read.format("delta").load(CURATED).where("event_type = 'stock.movement'").join(keys, ["product_id", "warehouse_id"])
              .groupBy("product_id", "warehouse_id").agg(F.sum("quantity_delta").alias("on_hand"), F.sum("reserved_delta").alias("reserved"),
                                                        F.max("occurred_at").alias("last_event_at"))).cache()
    merge_into(spark, levels, C_STOCK, ["product_id", "warehouse_id"])
    rows = levels.collect()
    alerts = []
    with pg() as c:
        for r in rows:
            c.execute("""INSERT INTO stock_levels (product_id, warehouse_id, on_hand, reserved, last_event_at) VALUES (%s, %s, %s, %s, %s)
                         ON CONFLICT (product_id, warehouse_id) DO UPDATE SET on_hand = EXCLUDED.on_hand, reserved = EXCLUDED.reserved,
                         last_event_at = EXCLUDED.last_event_at, updated_at = now()""", (r.product_id, r.warehouse_id, r.on_hand, r.reserved, r.last_event_at))
            avail = r.on_hand - r.reserved
            key = f"LOW_STOCK:{r.product_id}:{r.warehouse_id}"
            if avail <= LOW_STOCK_UNITS:
                msg = f"Référence {r.product_id}, entrepôt {r.warehouse_id} : {avail} unité(s) disponible(s) (seuil d'alerte {LOW_STOCK_UNITS})."
                upsert_alert(c, key, "LOW_STOCK", "CRITICAL" if avail <= 0 else "WARNING", f"{r.product_id}/{r.warehouse_id}", msg, r.last_event_at)
                alerts.append((key, "LOW_STOCK", "CRITICAL" if avail <= 0 else "WARNING", f"{r.product_id}/{r.warehouse_id}", msg, r.last_event_at, True))
            else:
                resolve_alert(c, key, "LOW_STOCK")
                alerts.append((key, "LOW_STOCK", "INFO", f"{r.product_id}/{r.warehouse_id}", "Stock rétabli", r.last_event_at, False))
    if alerts:
        a = spark.createDataFrame(alerts, "alert_key string, alert_type string, severity string, subject string, message string, raised_at timestamp, active boolean")
        merge_into(spark, a, C_ALERTS, ["alert_key"])
    # Saturation d'entrepôt : le dernier état (capacité, unités présentes) porté par les mouvements de CE lot, par entrepôt (le plus récent par temps événementiel)
    wh = (df.where("event_type = 'stock.movement'")
          .withColumn("cap", F.get_json_object("payload", "$.warehouse_capacity_units").cast("long")).withColumn("used", F.get_json_object("payload", "$.warehouse_used_units").cast("long"))
          .where("cap IS NOT NULL AND used IS NOT NULL AND cap > 0 AND used >= 0 AND warehouse_id IS NOT NULL")
          .withColumn("rn", F.row_number().over(Window.partitionBy("warehouse_id").orderBy(F.col("occurred_at").desc(), F.col("kafka_offset").desc()))).where("rn = 1")
          .select("warehouse_id", "cap", "used", "occurred_at").collect())
    if wh:
        wh_alerts = []
        with pg() as c:
            for r in wh:
                applied = apply_warehouse_state(c, int(r.warehouse_id), int(r.cap), int(r.used), r.occurred_at)
                if applied:
                    key, saturated = applied
                    wh_alerts.append((key, saturation.ALERT_TYPE, saturation.severity(int(r.used), int(r.cap)) if saturated else "INFO", str(int(r.warehouse_id)),
                                      saturation.message(int(r.warehouse_id), int(r.used), int(r.cap)) if saturated else "Saturation levée", r.occurred_at, saturated))
        if wh_alerts:
            a = spark.createDataFrame(wh_alerts, "alert_key string, alert_type string, severity string, subject string, message string, raised_at timestamp, active boolean")
            merge_into(spark, a, C_ALERTS, ["alert_key"])
    record_status("stock", batch_id, max((r.last_event_at for r in rows), default=None))
    levels.unpersist()
    compact_if_due(spark, C_STOCK, C_ALERTS)


# ----------------------------------------------------------------------------------------------------------------
def build_spark() -> SparkSession:
    b = (SparkSession.builder.appName("reloop-streaming")
         .config("spark.sql.extensions", "io.delta.sql.DeltaSparkSessionExtension")
         .config("spark.sql.catalog.spark_catalog", "org.apache.spark.sql.delta.catalog.DeltaCatalog")
         .config("spark.sql.session.timeZone", "UTC").config("spark.sql.ansi.enabled", "false")
         .config("spark.sql.shuffle.partitions", "4").config("spark.sql.streaming.metricsEnabled", "true")
         .config("spark.hadoop.fs.s3a.endpoint", S3["endpoint"]).config("spark.hadoop.fs.s3a.path.style.access", "true")
         .config("spark.hadoop.fs.s3a.connection.ssl.enabled", "false")
         .config("spark.hadoop.fs.s3a.access.key", S3["key"]).config("spark.hadoop.fs.s3a.secret.key", S3["secret"])
         .config("spark.hadoop.fs.s3a.aws.credentials.provider", "org.apache.hadoop.fs.s3a.SimpleAWSCredentialsProvider")
         .config("spark.metrics.namespace", "reloop").config("spark.ui.prometheus.enabled", "true")
         .config("spark.metrics.conf.*.sink.prometheusServlet.class", "org.apache.spark.metrics.sink.PrometheusServlet")
         .config("spark.metrics.conf.*.sink.prometheusServlet.path", "/metrics/prometheus")
         .config("spark.delta.logStore.s3a.impl", "io.delta.storage.S3SingleDriverLogStore"))
    return b.getOrCreate()


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s", stream=sys.stdout)
    pseudonym.require_key()      # sans clé : arrêt immédiat, jamais d'écriture en clair
    log.info("pseudonymisation active : clé %s (la valeur de la clé n'est jamais journalisée)", pseudonym.key_id())
    spark = build_spark()
    spark.sparkContext.setLogLevel("WARN")
    init_tables(spark)
    check_generation(spark)
    backfill_front(spark)
    spark.streams.addListener(Heartbeat())
    trig = {"processingTime": f"{TRIGGER} seconds"}

    kafka = (spark.readStream.format("kafka").option("kafka.bootstrap.servers", KAFKA).option("subscribePattern", TOPIC_PATTERN)
             .option("startingOffsets", "earliest").option("failOnDataLoss", "true" if STRICT_OFFSETS else "false").option("maxOffsetsPerTrigger", 20000)
             .option("kafka.metadata.max.age.ms", "10000").load())
    raw = kafka.select(F.col("topic"), F.col("partition").alias("kafka_partition"), F.col("offset").alias("kafka_offset"), F.col("timestamp").alias("kafka_ts"),
                       F.col("key").cast("string").alias("key"), F.col("value").cast("string").alias("value"),
                       F.current_timestamp().alias("ingested_at")).withColumn("ingest_date", F.to_date("ingested_at"))
    q_raw = (raw.writeStream.queryName("raw_events").foreachBatch(raw_batch).option("checkpointLocation", CKPT["raw"])
             .trigger(**trig).start())

    q_proc = (spark.readStream.format("delta").option("maxFilesPerTrigger", 20).load(RAW).writeStream.queryName("process_events")
              .foreachBatch(process_batch).option("checkpointLocation", CKPT["process"]).trigger(**trig).start())

    curated = spark.readStream.format("delta").option("maxFilesPerTrigger", 50).load(CURATED)
    windows = (curated.where(F.col("event_type").isin("order.created", "payment.succeeded", "payment.declined"))
               .withWatermark("occurred_at", f"{LATE_MINUTES} minutes")
               .groupBy(F.window("occurred_at", "1 minute").alias("w"))
               .agg(F.count(F.when(F.col("event_type") == "order.created", 1)).alias("orders"),
                    F.sum(F.when(F.col("event_type") == "order.created", F.col("total_cents"))).alias("revenue_cents"),
                    F.sum(F.when(F.col("event_type") == "order.created", F.col("items_count"))).alias("items"),
                    F.count(F.when(F.col("event_type") == "payment.succeeded", 1)).alias("succeeded"),
                    F.count(F.when(F.col("event_type") == "payment.declined", 1)).alias("declined"),
                    F.sum(F.when(F.col("event_type") == "payment.succeeded", F.col("amount_cents"))).alias("succeeded_cents")))
    q_win = (windows.writeStream.queryName("windows_1m").outputMode("update").foreachBatch(windows_batch)
             .option("checkpointLocation", CKPT["windows"]).trigger(**trig).start())
    q_stock = (curated.writeStream.queryName("stock_levels").foreachBatch(stock_batch)
               .option("checkpointLocation", CKPT["stock"]).trigger(**trig).start())
    threading.Thread(target=maintenance, args=(spark,), name="delta-maintenance", daemon=True).start()
    threading.Thread(target=cart_watch, args=(spark,), name="cart-watch", daemon=True).start()
    log.info("requêtes démarrées : %s ; compaction des petits fichiers active (>= %d fichiers)", [q.name for q in (q_raw, q_proc, q_win, q_stock)], COMPACT_MIN_FILES)
    spark.streams.awaitAnyTermination()
    return 1  # une requête s'est arrêtée : sortir en erreur pour que l'orchestrateur redémarre et reprenne au checkpoint


if __name__ == "__main__":
    sys.exit(main())

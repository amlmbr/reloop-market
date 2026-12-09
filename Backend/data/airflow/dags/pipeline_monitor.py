"""DAG « reloop_pipeline_monitor » : toutes les 5 minutes, vérifie la chaîne Kafka -> Spark Structured Streaming.

    topics Kafka ─┐
                  ├─► bilan (échoue si quelque chose cloche)
    Spark vivant ─┘

Lecture seule : aucune écriture dans Kafka, Spark ou les bases ; aucun identifiant n'est nécessaire (Kafka en clair sur le réseau Compose, Spark expose
ses métriques sans authentification). Airflow SURVEILLE le streaming, il ne le démarre pas : le pipeline est un service continu (voir ADR-029).
"""
from __future__ import annotations

import os
from datetime import timedelta

import pendulum
import requests
from airflow.decorators import dag, task
from airflow.exceptions import AirflowFailException
from airflow.models import Variable

from reloop_checks import EXPECTED_TOPICS, evaluate_spark, evaluate_topics, parse_streaming_metrics

KAFKA = os.environ.get("RELOOP_KAFKA_BOOTSTRAP", "kafka:9092")
SPARK_UI = os.environ.get("RELOOP_SPARK_UI", "http://spark-streaming:4040")


@dag(dag_id="reloop_pipeline_monitor", schedule="*/5 * * * *", start_date=pendulum.datetime(2026, 12, 1, tz="Europe/Paris"), catchup=False, max_active_runs=1,
     default_args={"retries": 2, "retry_delay": timedelta(seconds=30)}, tags=["reloop", "kafka", "spark", "supervision"],
     doc_md=__doc__)
def reloop_pipeline_monitor():
    @task
    def check_kafka() -> dict:
        from confluent_kafka import Consumer, TopicPartition
        from confluent_kafka.admin import AdminClient

        metadata = AdminClient({"bootstrap.servers": KAFKA, "socket.timeout.ms": 10_000}).list_topics(timeout=15)
        partitions = {t: len(m.partitions) for t, m in metadata.topics.items() if t in EXPECTED_TOPICS}
        consumer = Consumer({"bootstrap.servers": KAFKA, "group.id": "airflow-monitor", "enable.auto.commit": False})
        try:
            high = {t: sum(consumer.get_watermark_offsets(TopicPartition(t, p), timeout=10, cached=False)[1] for p in range(n)) for t, n in partitions.items()}
        finally:
            consumer.close()
        previous = Variable.get("reloop_kafka_high_watermarks", default_var=None, deserialize_json=True)
        Variable.set("reloop_kafka_high_watermarks", high, serialize_json=True)
        return evaluate_topics(partitions, high, previous)

    @task
    def check_spark() -> dict:
        apps = requests.get(f"{SPARK_UI}/api/v1/applications", timeout=10).json()
        metrics = parse_streaming_metrics(requests.get(f"{SPARK_UI}/metrics/prometheus/", timeout=10).text)
        return evaluate_spark(apps, metrics)

    @task(trigger_rule="all_done")
    def verdict(kafka: dict | None = None, spark: dict | None = None) -> dict:
        problems = (kafka or {"problems": ["contrôle Kafka non exécuté"]})["problems"] + (spark or {"problems": ["contrôle Spark non exécuté"]})["problems"]
        if problems:
            raise AirflowFailException("pipeline en défaut : " + " ; ".join(problems))
        return {"ok": True, "kafka": kafka, "spark": spark}

    verdict(check_kafka(), check_spark())


reloop_pipeline_monitor()

"""DAG « reloop_event_contract_check » : toutes les 15 minutes, relit les derniers messages de chaque topic Kafka et les confronte au contrat d'enveloppe.

Le pipeline Spark met en quarantaine ce qui est invalide ; ce contrôle voit le problème CÔTÉ PRODUCTEUR, avant qu'un événement d'un type que le pipeline ne connaît
pas (par exemple un nouveau type de service) ne se perde silencieusement en quarantaine. Lecture seule, sans identifiant. Le DAG échoue si un message est non conforme.
"""
from __future__ import annotations

import json
import os
from datetime import timedelta

import pendulum
from airflow.decorators import dag, task
from airflow.exceptions import AirflowFailException

from reloop_checks import EXPECTED_TOPICS, summarise_contract

KAFKA = os.environ.get("RELOOP_KAFKA_BOOTSTRAP", "kafka:9092")
CONTRACT = os.environ.get("RELOOP_ENVELOPE_CONTRACT", "/opt/reloop/contracts/envelope.v1.json")
SAMPLE = 200            # derniers messages relus par topic


@dag(dag_id="reloop_event_contract_check", schedule="*/15 * * * *", start_date=pendulum.datetime(2026, 12, 1, tz="Europe/Paris"), catchup=False, max_active_runs=1,
     default_args={"retries": 1, "retry_delay": timedelta(seconds=30)}, tags=["reloop", "kafka", "qualite"], doc_md=__doc__)
def reloop_event_contract_check():
    @task
    def sample_topics() -> dict[str, list]:
        from confluent_kafka import Consumer, TopicPartition

        consumer = Consumer({"bootstrap.servers": KAFKA, "group.id": "airflow-contract-check", "enable.auto.commit": False})
        out: dict[str, list] = {}
        try:
            for topic in EXPECTED_TOPICS:
                messages: list = []
                partitions = consumer.list_topics(topic, timeout=15).topics[topic].partitions
                for p in partitions:
                    low, high = consumer.get_watermark_offsets(TopicPartition(topic, p), timeout=10, cached=False)
                    start = max(low, high - SAMPLE // len(partitions))
                    if high <= start:
                        continue
                    consumer.assign([TopicPartition(topic, p, start)])
                    for msg in consumer.consume(num_messages=high - start, timeout=10):
                        if msg.error():
                            continue
                        try:
                            messages.append(json.loads(msg.value()))
                        except (ValueError, TypeError):
                            messages.append("message illisible (JSON invalide)")      # non conforme : sera compté et expliqué
                out[topic] = messages
        finally:
            consumer.close()
        return out

    @task
    def validate(samples: dict[str, list]) -> dict:
        with open(CONTRACT, encoding="utf-8") as f:
            report = summarise_contract(samples, json.load(f))
        if not report["ok"]:
            raise AirflowFailException("événements non conformes au contrat : " + " ; ".join(report["problems"]))
        return report

    validate(sample_topics())


reloop_event_contract_check()

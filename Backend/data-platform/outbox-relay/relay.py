#!/usr/bin/env python3
"""Relais de l'outbox transactionnelle vers Kafka (at-least-once).

Chaque service possède sa propre table `outbox_events` : le relais s'y connecte avec le rôle d'EXÉCUTION de CE service
(orders_svc, inventory_svc, payments_svc), jamais avec un rôle plus large, et ne lit donc que l'outbox de chaque propriétaire.

Garantie : un événement est marqué `published_at` seulement après l'accusé de réception de Kafka (acks=all, producteur idempotent).
Si le relais s'arrête entre l'envoi et la validation SQL, l'événement sera renvoyé : c'est le niveau **at-least-once** ; le consommateur
déduplique par `event_id` (pipeline Spark, voir docs/architecture/data-platform.md).
"""
from __future__ import annotations

import json
import logging
import os
import signal
import sys
import time
from datetime import timezone

import psycopg
from confluent_kafka import KafkaException, Producer
from prometheus_client import Counter, Gauge, start_http_server

log = logging.getLogger("outbox-relay")

SERVICES = [  # (nom, rôle PostgreSQL d'exécution, variable du mot de passe)
    ("orders", "orders_svc", "PG_ORDERS_SVC_PASSWORD"),
    ("inventory", "inventory_svc", "PG_INVENTORY_SVC_PASSWORD"),
    ("payments", "payments_svc", "PG_PAYMENTS_SVC_PASSWORD"),
    ("repairs", "repairs_svc", "PG_REPAIRS_SVC_PASSWORD"),
]
BATCH = int(os.environ.get("RELAY_BATCH_SIZE", "200"))
IDLE_SECONDS = float(os.environ.get("RELAY_IDLE_SECONDS", "0.5"))

PUBLISHED = Counter("outbox_relay_published_total", "Événements publiés dans Kafka", ["service"])
FAILED = Counter("outbox_relay_failed_total", "Événements dont la publication a échoué", ["service"])
PENDING = Gauge("outbox_relay_pending", "Événements non encore publiés", ["service"])
LAST_OK = Gauge("outbox_relay_last_success_timestamp_seconds", "Dernier lot publié", ["service"])

_stop = False


def _handle_stop(*_):
    global _stop
    _stop = True


def envelope(row: tuple) -> dict:
    event_id, event_type, version, aggregate_id, correlation_id, occurred_at, payload = row
    return {
        "event_id": str(event_id),
        "event_type": event_type,
        "schema_version": version,
        "occurred_at": occurred_at.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z",
        "aggregate_id": aggregate_id,
        "correlation_id": correlation_id,
        "payload": payload,
    }


def make_producer() -> Producer:
    return Producer({
        "bootstrap.servers": os.environ.get("KAFKA_BOOTSTRAP", "kafka:9092"),
        "enable.idempotence": True, "acks": "all", "compression.type": "lz4",
        "linger.ms": 20, "message.timeout.ms": 15000, "client.id": "reloop-outbox-relay",
    })


def connect(role: str, password_var: str) -> psycopg.Connection:
    return psycopg.connect(host=os.environ.get("PG_HOST", "postgres"), port=int(os.environ.get("PG_PORT", "5432")), dbname="reloop",
                           user=role, password=os.environ[password_var], connect_timeout=5, autocommit=False)


def relay_once(conn: psycopg.Connection, producer: Producer, service: str) -> int:
    """Publie un lot ; retourne le nombre d'événements publiés. Les verrous de ligne évitent qu'un second relais prenne les mêmes lignes."""
    topic = f"reloop.{service}.events"
    with conn.transaction():
        rows = conn.execute(
            "SELECT event_id, event_type, schema_version, aggregate_id, correlation_id, occurred_at, payload "
            "FROM outbox_events WHERE published_at IS NULL ORDER BY occurred_at, event_id LIMIT %s FOR UPDATE SKIP LOCKED", (BATCH,)).fetchall()
        if not rows:
            return 0
        ok: list = []
        failed: list = []

        def on_delivery(err, msg, event_id=None):
            (failed if err else ok).append(event_id)

        for row in rows:
            eid = row[0]
            producer.produce(topic, key=row[3].encode(), value=json.dumps(envelope(row), separators=(",", ":")).encode(),
                             headers=[("event_type", row[1].encode()), ("source", service.encode())],
                             on_delivery=lambda err, msg, e=eid: on_delivery(err, msg, e))
        producer.flush(20)
        sent = set(ok)
        unknown = [r[0] for r in rows if r[0] not in sent and r[0] not in failed]  # pas d'accusé : traité comme échec
        failed += unknown
        if sent:
            conn.execute("UPDATE outbox_events SET published_at = now(), publish_attempts = publish_attempts + 1 WHERE event_id = ANY(%s)", (list(sent),))
        if failed:
            conn.execute("UPDATE outbox_events SET publish_attempts = publish_attempts + 1 WHERE event_id = ANY(%s)", (failed,))
    PUBLISHED.labels(service).inc(len(sent))
    FAILED.labels(service).inc(len(failed))
    if sent:
        LAST_OK.labels(service).set_to_current_time()
    return len(sent)


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s", stream=sys.stdout)
    signal.signal(signal.SIGTERM, _handle_stop)
    signal.signal(signal.SIGINT, _handle_stop)
    start_http_server(int(os.environ.get("METRICS_PORT", "9108")))
    producer = make_producer()
    conns: dict[str, psycopg.Connection] = {}
    log.info("relais démarré : %s -> %s", [s[0] for s in SERVICES], os.environ.get("KAFKA_BOOTSTRAP", "kafka:9092"))
    while not _stop:
        moved = 0
        for service, role, pw_var in SERVICES:
            try:
                if service not in conns or conns[service].closed:
                    conns[service] = connect(role, pw_var)
                moved += relay_once(conns[service], producer, service)
                PENDING.labels(service).set(conns[service].execute("SELECT count(*) FROM outbox_events WHERE published_at IS NULL").fetchone()[0])
                conns[service].commit()
            except (psycopg.Error, KafkaException) as e:
                log.warning("service=%s erreur : %s", service, e)
                stale = conns.pop(service, None)  # reconnexion au prochain tour
                if stale is not None:
                    try:
                        stale.close()
                    except psycopg.Error:
                        pass
                time.sleep(2)
        if moved:
            log.info("lot publié : %d événements", moved)
        else:
            time.sleep(IDLE_SECONDS)
    producer.flush(10)
    log.info("relais arrêté")
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Vérifications du pipeline (Airflow n'est pas nécessaire) : métriques Spark, topics Kafka, contrat d'enveloppe."""
import json
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "dags"))
import reloop_checks as C  # noqa: E402

SCHEMA = json.loads((HERE.parents[2] / "contracts" / "events" / "envelope.v1.json").read_text(encoding="utf-8"))
METRICS = "\n".join(f'metrics_reloop_driver_spark_streaming_{q}_{n}_Number{{type="gauges"}} {v}'
                    for q in C.EXPECTED_QUERIES for n, v in (("latency", 250), ("inputRate_total", 0.0), ("processingRate_total", 12.5)))
RUNNING = [{"id": "local-1", "attempts": [{"completed": False}]}]


def message(**changes):
    base = {"event_id": "6b0c7f0e-5c3e-4d6f-8a4e-0d2b6f1f3a11", "event_type": "order.created", "schema_version": 1, "occurred_at": "2026-12-09T08:00:00Z",
            "aggregate_id": "1", "correlation_id": "c-1", "payload": {"order_id": 1}}
    return {**base, **changes}


def test_spark_metrics_are_parsed_per_query_and_a_healthy_pipeline_has_no_problem():
    parsed = C.parse_streaming_metrics(METRICS)
    assert set(parsed) == set(C.EXPECTED_QUERIES) and parsed["raw_events"] == {"latency_ms": 250.0, "input_rate": 0.0, "processing_rate": 12.5}
    assert C.evaluate_spark(RUNNING, parsed) == {"ok": True, "problems": [], "queries": {q: parsed[q] for q in C.EXPECTED_QUERIES}, "applications_running": 1}


def test_a_stopped_application_a_missing_query_and_a_slow_query_are_each_reported():
    parsed = C.parse_streaming_metrics(METRICS)
    parsed.pop("stock_levels")
    parsed["raw_events"]["latency_ms"] = 120_000
    report = C.evaluate_spark([{"id": "x", "attempts": [{"completed": True}]}], parsed)
    assert not report["ok"] and len(report["problems"]) == 3
    assert any("aucune application Spark en cours" in p for p in report["problems"])
    assert any("stock_levels" in p and "absente" in p for p in report["problems"]) and any("raw_events" in p and "120 s" in p for p in report["problems"])


def test_topics_must_exist_with_their_partitions_and_the_throughput_is_the_offset_difference():
    parts = {t: 3 for t in C.EXPECTED_TOPICS}
    high = {t: 100 for t in C.EXPECTED_TOPICS}
    report = C.evaluate_topics(parts, high, {t: 90 for t in C.EXPECTED_TOPICS})
    assert report["ok"] and report["new_events_since_last_run"]["reloop.orders.events"] == 10 and report["total_events"] == 400
    damaged = {k: v for k, v in parts.items() if k != "reloop.repairs.events"}
    damaged["reloop.orders.events"] = 1
    broken = C.evaluate_topics(damaged, high, {t: 500 for t in C.EXPECTED_TOPICS})
    assert not broken["ok"] and any("reloop.repairs.events introuvable" in p for p in broken["problems"])
    assert any("1 partition(s) au lieu de 3" in p for p in broken["problems"]) and any("décalage a diminué" in p for p in broken["problems"])


@pytest.mark.parametrize("changes,expected", [
    ({}, []), ({"event_type": "order.teleported"}, ["type d'événement inconnu du contrat : order.teleported"]),
    ({"event_id": "pas-un-uuid"}, ["event_id n'est pas un UUID"]), ({"occurred_at": "hier"}, ["occurred_at n'est pas une date ISO 8601"]),
    ({"schema_version": 0}, ["schema_version invalide"]), ({"payload": []}, ["payload n'est pas un objet"]), ({"secret": "x"}, ["champs inconnus : secret"]),
    ({"event_type": "order.cancelled"}, []), ({"event_type": "payment.refunded"}, []),
])
def test_envelope_validation_follows_the_contract(changes, expected):
    assert C.validate_envelope(message(**changes), SCHEMA) == expected


def test_a_missing_field_and_a_non_object_are_reported():
    broken = message()
    del broken["correlation_id"]
    assert C.validate_envelope(broken, SCHEMA) == ["champ obligatoire absent : correlation_id"]
    assert C.validate_envelope("texte", SCHEMA) == ["le message n'est pas un objet JSON"]


def test_the_contract_summary_counts_invalid_messages_per_topic():
    report = C.summarise_contract({"reloop.orders.events": [message(), message(event_type="x"), message(event_type="x")], "reloop.payments.events": [message()]}, SCHEMA)
    assert not report["ok"] and report["invalid_total"] == 2 and report["topics"]["reloop.payments.events"]["invalid"] == 0
    assert "reloop.orders.events : 2 message(s) non conforme(s) sur 3" in report["problems"][0]


def test_the_event_types_the_pipeline_accepts_match_the_contract():
    pipeline = (HERE.parents[1] / "streaming" / "pipeline.py").read_text(encoding="utf-8")
    declared = json.loads("[" + pipeline.split("EVENT_TYPES = [", 1)[1].split("]", 1)[0].replace("\n", " ") + "]")
    assert sorted(declared) == sorted(SCHEMA["properties"]["event_type"]["enum"]), "le pipeline et le contrat doivent déclarer les mêmes types d'événements"

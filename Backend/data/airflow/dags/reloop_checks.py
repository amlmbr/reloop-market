"""Vérifications du pipeline temps réel (Kafka -> Spark Structured Streaming), en fonctions PURES : sans Airflow, sans réseau, testables à part.

Les DAGs (pipeline_monitor.py, event_contract_check.py) ne font que collecter les mesures (Kafka, Spark) et appeler ces fonctions ; chaque fonction renvoie
{"ok": bool, "problems": [...], ...} : un problème est une phrase lisible, jamais un code à deviner.
"""
from __future__ import annotations

import re
from datetime import datetime
from typing import Any

EXPECTED_TOPICS = [f"reloop.{service}.events" for service in ("orders", "inventory", "payments", "repairs")]
EXPECTED_PARTITIONS = 3
EXPECTED_QUERIES = ("raw_events", "process_events", "windows_1m", "stock_levels")      # noms des requêtes de streaming de pipeline.py
MAX_LATENCY_MS = 60_000                                                                # un déclenchement dure normalement quelques secondes

UUID_RE = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
ISO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?(Z|[+-]\d{2}:\d{2})$")
METRIC_RE = re.compile(r"^metrics_reloop_driver_spark_streaming_(?P<query>[a-z0-9_]+?)_(?P<name>latency|inputRate_total|processingRate_total)_Number\{[^}]*\}\s+(?P<value>\S+)$")


def parse_streaming_metrics(prometheus_text: str) -> dict[str, dict[str, float]]:
    """Latence (ms) et débits (lignes/s) de chaque requête de streaming, lus dans l'export Prometheus de Spark."""
    out: dict[str, dict[str, float]] = {}
    for line in prometheus_text.splitlines():
        m = METRIC_RE.match(line.strip())
        if m:
            key = {"latency": "latency_ms", "inputRate_total": "input_rate", "processingRate_total": "processing_rate"}[m["name"]]
            out.setdefault(m["query"], {})[key] = float(m["value"])
    return out


def evaluate_spark(applications: list[dict], metrics: dict[str, dict[str, float]], expected: tuple[str, ...] = EXPECTED_QUERIES, max_latency_ms: float = MAX_LATENCY_MS) -> dict[str, Any]:
    """Spark vit-il ? Une application en cours, et les quatre requêtes de streaming présentes avec une latence raisonnable."""
    problems: list[str] = []
    running = [a for a in applications if a.get("attempts") and not a["attempts"][-1].get("completed", True)]
    if not running:
        problems.append("aucune application Spark en cours d'exécution (le pipeline est arrêté ou en redémarrage)")
    for query in expected:
        m = metrics.get(query)
        if m is None:
            problems.append(f"requête de streaming « {query} » absente des métriques")
        elif m.get("latency_ms", 0) > max_latency_ms:
            problems.append(f"requête « {query} » : latence {m['latency_ms'] / 1000:.0f} s (seuil {max_latency_ms / 1000:.0f} s)")
    return {"ok": not problems, "problems": problems, "queries": {q: metrics.get(q) for q in expected}, "applications_running": len(running)}


def evaluate_topics(partitions_by_topic: dict[str, int], high_watermarks: dict[str, int], previous: dict[str, int] | None,
                    expected: list[str] = EXPECTED_TOPICS, expected_partitions: int = EXPECTED_PARTITIONS) -> dict[str, Any]:
    """Les topics attendus existent avec leurs partitions ; l'écart de décalage depuis le passage précédent donne le débit observé."""
    problems = []
    for topic in expected:
        if topic not in partitions_by_topic:
            problems.append(f"topic {topic} introuvable")
        elif partitions_by_topic[topic] != expected_partitions:
            problems.append(f"topic {topic} : {partitions_by_topic[topic]} partition(s) au lieu de {expected_partitions}")
    grown = {t: high_watermarks[t] - previous[t] for t in high_watermarks if previous and t in previous and high_watermarks[t] >= previous[t]}
    shrunk = [t for t in high_watermarks if previous and t in previous and high_watermarks[t] < previous[t]]
    for topic in shrunk:
        problems.append(f"topic {topic} : le décalage a diminué (topic recréé ou purgé ?)")
    return {"ok": not problems, "problems": problems, "new_events_since_last_run": grown, "total_events": sum(high_watermarks.values())}


def validate_envelope(message: Any, schema: dict) -> list[str]:
    """Contrôle d'une enveloppe d'événement contre Backend/contracts/events/envelope.v1.json : champs obligatoires, identifiant, type connu, version, date."""
    if not isinstance(message, dict):
        return ["le message n'est pas un objet JSON"]
    problems = [f"champ obligatoire absent : {f}" for f in schema["required"] if f not in message]
    extra = sorted(set(message) - set(schema["properties"]))
    if extra:
        problems.append("champs inconnus : " + ", ".join(extra))
    if "event_id" in message and not (isinstance(message["event_id"], str) and UUID_RE.match(message["event_id"])):
        problems.append("event_id n'est pas un UUID")
    kind = message.get("event_type")
    if "event_type" in message and kind not in schema["properties"]["event_type"]["enum"]:
        problems.append(f"type d'événement inconnu du contrat : {kind}")
    if "schema_version" in message and not (isinstance(message["schema_version"], int) and message["schema_version"] >= 1):
        problems.append("schema_version invalide")
    if "occurred_at" in message and not (isinstance(message["occurred_at"], str) and ISO_RE.match(message["occurred_at"])):
        problems.append("occurred_at n'est pas une date ISO 8601")
    else:
        try:
            datetime.fromisoformat(str(message.get("occurred_at", "")).replace("Z", "+00:00"))
        except ValueError:
            problems.append("occurred_at illisible")
    if "payload" in message and not isinstance(message["payload"], dict):
        problems.append("payload n'est pas un objet")
    return problems


def summarise_contract(samples: dict[str, list[Any]], schema: dict) -> dict[str, Any]:
    """Bilan par topic des messages échantillonnés : combien sont conformes, et les motifs les plus fréquents."""
    report: dict[str, Any] = {}
    invalid_total = 0
    for topic, messages in samples.items():
        reasons: dict[str, int] = {}
        bad = 0
        for message in messages:
            problems = validate_envelope(message, schema)
            if problems:
                bad += 1
                for p in problems:
                    reasons[p] = reasons.get(p, 0) + 1
        invalid_total += bad
        report[topic] = {"checked": len(messages), "invalid": bad, "reasons": dict(sorted(reasons.items(), key=lambda x: -x[1])[:5])}
    return {"ok": invalid_total == 0, "invalid_total": invalid_total, "topics": report,
            "problems": [f"{t} : {r['invalid']} message(s) non conforme(s) sur {r['checked']} — {', '.join(r['reasons'])}" for t, r in report.items() if r["invalid"]]}

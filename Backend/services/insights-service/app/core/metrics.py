"""Métriques d'état du pipeline, lues dans le schéma analytics à chaque collecte Prometheus.

Le RETARD Kafka se calcule dans Prometheus : offset de fin du topic (kafka-exporter) − `reloop_pipeline_ingested_offset` (ci-dessous).
Aucune de ces métriques n'est inventée : chacune est la valeur d'une ligne de la base à l'instant de la collecte.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone

from prometheus_client import Counter, Histogram
from prometheus_client.core import GaugeMetricFamily

log = logging.getLogger("reloop.metrics")

REQUESTS = Counter("insights_http_requests_total", "Requêtes HTTP", ["method", "path", "status"])
LATENCY = Histogram("insights_http_request_duration_seconds", "Durée des requêtes", ["path"], buckets=(0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5))


class PipelineCollector:
    def __init__(self, repo):
        self.repo = repo

    def collect(self):
        offsets = GaugeMetricFamily("reloop_pipeline_ingested_offset", "Prochain offset Kafka à ingérer (zone raw), par partition", labels=["topic", "partition"])
        age = GaugeMetricFamily("reloop_pipeline_age_seconds", "Secondes depuis le dernier signe de vie du pipeline (lot vide compris)", labels=["pipeline"])
        events = GaugeMetricFamily("reloop_pipeline_events", "Événements cumulés par issue (valid, invalid, duplicate, late)", labels=["pipeline", "kind"])
        up = GaugeMetricFamily("reloop_pipeline_metrics_up", "1 si l'état du pipeline a pu être lu dans analytics")
        try:
            for r in self.repo.ingest_offsets():
                offsets.add_metric([r["topic"], str(r["partition_id"])], r["next_offset"])
            now = datetime.now(timezone.utc)
            for name, st in self.repo.pipeline_status().items():
                if st.get("heartbeat_at"):
                    age.add_metric([name], (now - st["heartbeat_at"]).total_seconds())
                for kind in ("valid", "invalid", "duplicate", "late"):
                    events.add_metric([name, kind], st[f"events_{kind}"])
            up.add_metric([], 1)
        except Exception as e:  # noqa: BLE001 : une base indisponible ne doit pas faire échouer la collecte
            log.warning("métriques du pipeline indisponibles : %s", type(e).__name__)
            up.add_metric([], 0)
        yield from (offsets, age, events, up)

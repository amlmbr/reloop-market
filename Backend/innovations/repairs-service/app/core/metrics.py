"""Métriques Prometheus du service (exposées sur /metrics, réseau interne seulement : la gateway ne route pas /metrics)."""
from prometheus_client import Counter, Histogram

REQUESTS = Counter("repairs_http_requests_total", "Requêtes HTTP", ["method", "path", "status"])
LATENCY = Histogram("repairs_http_request_duration_seconds", "Durée des requêtes", ["path"], buckets=(0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5))

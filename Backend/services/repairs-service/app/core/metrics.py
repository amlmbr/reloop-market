"""Métriques Prometheus du service (exposées sur /metrics, réseau interne seulement : la gateway ne route pas /metrics)."""
from prometheus_client import Counter, Histogram

REQUESTS = Counter("repairs_http_requests_total", "Requêtes HTTP", ["method", "path", "status"])
LATENCY = Histogram("repairs_http_request_duration_seconds", "Durée des requêtes", ["path"], buckets=(0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5))
DOWNSTREAM_CALLS = Counter("repairs_downstream_calls_total", "Appels de repairs-service vers les autres services : cible et issue (ok, retry_ok, deadline, unavailable, denied, error)", ["target", "outcome"])
DOWNSTREAM_SECONDS = Histogram("repairs_downstream_call_duration_seconds", "Durée d'un appel vers un autre service", ["target"], buckets=(0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2, 4, 8))
REPAIRER_ACTIONS = Counter("repairs_repairer_actions_total", "Actions sur les réparateurs partenaires et leurs interventions (catégories seulement)", ["action"])

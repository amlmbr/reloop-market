"""Métriques Prometheus (/metrics, réseau interne uniquement) : décisions de validation, durée, état du cache JWKS."""
from prometheus_client import Counter, Gauge, Histogram

DECISIONS = Counter("gwauth_decisions_total", "Décisions du validateur de jetons", ["outcome", "reason"])
DURATION = Histogram("gwauth_validation_duration_seconds", "Durée de validation d'un jeton", buckets=(0.0005, 0.001, 0.0025, 0.005, 0.01, 0.025, 0.05, 0.1, 0.5, 3))
JWKS_REFRESH = Counter("gwauth_jwks_refresh_total", "Rechargements du JWKS Keycloak", ["result"])
JWKS_AGE = Gauge("gwauth_jwks_age_seconds", "Âge des clés en cache (secondes ; -1 si aucune clé chargée)")

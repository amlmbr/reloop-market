"""Identifiant de corrélation (X-Correlation-Id) et mesure de chaque requête."""
from __future__ import annotations

import time
import uuid

from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware

from .metrics import LATENCY, REQUESTS


class CorrelationMetricsMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        cid = (request.headers.get("x-correlation-id") or str(uuid.uuid4()))[:100]
        request.state.correlation_id = cid
        started = time.perf_counter()
        response = await call_next(request)
        response.headers["X-Correlation-Id"] = cid
        route = request.scope.get("route")
        path = getattr(route, "path", "inconnu")  # gabarit de route : pas d'explosion de cardinalité
        REQUESTS.labels(request.method, path, str(response.status_code)).inc()
        LATENCY.labels(path).observe(time.perf_counter() - started)
        return response

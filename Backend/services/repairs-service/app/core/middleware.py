"""Identifiant de corrélation (X-Correlation-Id) et mesure de chaque requête."""
from __future__ import annotations

import time
import uuid

from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware

from .correlation import current_correlation_id
from .metrics import LATENCY, REQUESTS


class CorrelationMetricsMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        cid = (request.headers.get("x-correlation-id") or str(uuid.uuid4()))[:100]
        request.state.correlation_id = cid
        started = time.perf_counter()
        token = current_correlation_id.set(cid)           # lu par le client gRPC : la même valeur traverse la passerelle, repairs et stock-service
        try:
            response = await call_next(request)
        finally:
            current_correlation_id.reset(token)
        response.headers["X-Correlation-Id"] = cid
        path = getattr(request.scope.get("route"), "path", "inconnu")
        REQUESTS.labels(request.method, path, str(response.status_code)).inc()
        LATENCY.labels(path).observe(time.perf_counter() - started)
        return response

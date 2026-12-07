"""Sondes d'état et métriques Prometheus (réseau interne uniquement : la gateway ne route pas /metrics)."""
from __future__ import annotations

from fastapi import APIRouter, Request, Response
from fastapi.responses import PlainTextResponse
from prometheus_client import CONTENT_TYPE_LATEST, CollectorRegistry, generate_latest


def build_health_router(pipeline_registry: CollectorRegistry) -> APIRouter:
    router = APIRouter()

    @router.get("/health/live")
    def live() -> dict:
        return {"status": "UP"}

    @router.get("/health/ready")
    def ready(request: Request, response: Response) -> dict:
        try:
            request.app.state.repo.ping()
            db = "UP"
        except Exception:
            db, response.status_code = "DOWN", 503
        return {"status": "UP" if db == "UP" else "DOWN", "dependencies": {"postgresql": db}}

    @router.get("/metrics", include_in_schema=False)
    def metrics() -> PlainTextResponse:
        return PlainTextResponse(generate_latest() + generate_latest(pipeline_registry), media_type=CONTENT_TYPE_LATEST)

    return router

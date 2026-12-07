"""Sondes d'état et métriques Prometheus (réseau interne uniquement : la gateway ne route pas /metrics)."""
from __future__ import annotations

from fastapi import APIRouter, Request, Response
from fastapi.responses import PlainTextResponse
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

router = APIRouter()


@router.get("/health/live")
def live() -> dict:
    return {"status": "UP"}


@router.get("/health/ready")
def ready(request: Request, response: Response) -> dict:
    try:
        request.app.state.service.repo.ping()
        db = "UP"
    except Exception:
        db, response.status_code = "DOWN", 503
    return {"status": db, "dependencies": {"postgresql": db}}


@router.get("/metrics", include_in_schema=False)
def metrics() -> PlainTextResponse:
    return PlainTextResponse(generate_latest(), media_type=CONTENT_TYPE_LATEST)

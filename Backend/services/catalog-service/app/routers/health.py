"""Sondes d'état (liveness, readiness avec MongoDB) et métriques Prometheus (réseau interne : la gateway ne route pas /metrics)."""
from __future__ import annotations

from fastapi import APIRouter, Request, Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

router = APIRouter()


@router.get("/health/live")
async def live() -> dict:
    return {"status": "UP"}


@router.get("/health/ready")
async def ready(request: Request, response: Response) -> dict:
    try:
        await request.app.state.mongo[request.app.state.settings.mongo_db].command("ping")
        mongo = "UP"
    except Exception:
        mongo, response.status_code = "DOWN", 503
    return {"status": "UP" if mongo == "UP" else "DOWN", "dependencies": {"mongodb": mongo}}


@router.get("/metrics", include_in_schema=False)
async def metrics() -> Response:
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

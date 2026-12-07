"""Sondes d'état et métriques Prometheus (réseau interne : la gateway ne route pas /metrics)."""
from __future__ import annotations

from fastapi import APIRouter, Request, Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from ..core.metrics import JWKS_AGE

router = APIRouter()


@router.get("/health/live")
def live() -> dict:
    return {"status": "UP"}


@router.get("/health/ready")
def ready(request: Request) -> dict:
    """UP dès que le processus répond. L'état des clés est un renseignement : sans clé, chaque jeton est refusé (échec fermé)."""
    age = request.app.state.keys.age()
    JWKS_AGE.set(age)
    return {"status": "UP", "jwks": "loaded" if age >= 0 else "not_loaded", "jwks_age_seconds": round(age, 1)}


@router.get("/metrics", include_in_schema=False)
def metrics(request: Request) -> Response:
    JWKS_AGE.set(request.app.state.keys.age())
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

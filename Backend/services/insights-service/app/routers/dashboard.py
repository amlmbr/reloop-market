"""Routes /v1/dashboard/* et /v1/alerts : lecture des indicateurs calculés par le pipeline (schéma analytics). Droit vérifié ici, calcul dans DashboardService."""
from __future__ import annotations

from datetime import datetime
from typing import Callable

from fastapi import APIRouter, Depends, Query, Request

from ..exceptions.handlers import problem
from ..security import Principal
from ..services.dashboard_service import DashboardService

READERS = ("admin", "catalog_manager", "analyst", "logistics")


def dashboard(request: Request) -> DashboardService:
    return DashboardService(request.app.state.repo, request.app.state.settings)


def build_dashboard_router(require: Callable) -> APIRouter:
    router = APIRouter()

    @router.get("/v1/dashboard/summary")
    def summary(hours: int = Query(24, ge=1, le=24 * 31), _: Principal = Depends(require(*READERS)), s: DashboardService = Depends(dashboard)) -> dict:
        return s.summary(hours)

    @router.get("/v1/dashboard/sales-series")
    def sales_series(request: Request, from_: datetime | None = Query(None, alias="from"), to: datetime | None = None,
                     _: Principal = Depends(require(*READERS)), s: DashboardService = Depends(dashboard)):
        try:
            return s.sales_series(from_, to)
        except ValueError as e:
            return problem(request, 422, "VALIDATION_ERROR", str(e))

    @router.get("/v1/dashboard/pipeline")
    def pipeline(_: Principal = Depends(require(*READERS)), s: DashboardService = Depends(dashboard)) -> dict:
        return s.pipeline()

    @router.get("/v1/alerts")
    def alerts(request: Request, type: str | None = None, _: Principal = Depends(require(*READERS)), s: DashboardService = Depends(dashboard)):
        try:
            return s.alerts(type)
        except ValueError as e:
            return problem(request, 422, "VALIDATION_ERROR", "type d'alerte inconnu", detail=str(e))

    return router

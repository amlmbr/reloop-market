"""Routes /v1/reports/weekly-revenue : historique, consultation, téléchargement et relance autorisée du rapport hebdomadaire du chiffre d'affaires (ADR-035)."""
from __future__ import annotations

from datetime import date
from typing import Callable

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel

from ..security import Principal
from ..services import monthly_revenue
from ..services.report_service import FORMATS, READ_ROLES, RUN_ROLES, ReportService


class RunBody(BaseModel):
    week_start: date


def reports(request: Request) -> ReportService:
    if getattr(request.app.state, "reports", None) is None:
        raise HTTPException(503, "les rapports ne sont pas disponibles (base injoignable)")
    return ReportService(request.app.state.reports)


def build_reports_router(require: Callable) -> APIRouter:
    router = APIRouter()

    @router.get("/v1/reports/monthly-revenue")
    def monthly(month: str = Query(..., min_length=7, max_length=7), p: Principal = Depends(require(*READ_ROLES)), s: ReportService = Depends(reports)):
        return s.monthly(p, month)

    @router.get("/v1/reports/monthly-revenue/file")
    def monthly_file(month: str = Query(..., min_length=7, max_length=7), p: Principal = Depends(require(*READ_ROLES)), s: ReportService = Depends(reports)):
        summary = s.monthly(p, month)
        return Response(content=monthly_revenue.to_csv(summary).encode("utf-8-sig"), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="chiffre-affaires-{summary["month"]}.csv"', "Cache-Control": "private, no-store"})

    @router.get("/v1/reports/weekly-revenue")
    def list_(current_only: bool = Query(True), page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100),
              p: Principal = Depends(require(*READ_ROLES)), s: ReportService = Depends(reports)):
        return s.list(p, current_only, page, page_size)

    @router.get("/v1/reports/weekly-revenue/requests")
    def requests_(limit: int = Query(20, ge=1, le=100), p: Principal = Depends(require(*READ_ROLES)), s: ReportService = Depends(reports)):
        return s.requests(p, limit)

    @router.get("/v1/reports/weekly-revenue/{report_id}")
    def get(report_id: int, p: Principal = Depends(require(*READ_ROLES)), s: ReportService = Depends(reports)):
        return s.detail(p, report_id)

    @router.get("/v1/reports/weekly-revenue/{report_id}/files/{fmt}")
    def download(report_id: int, fmt: str, p: Principal = Depends(require(*READ_ROLES)), s: ReportService = Depends(reports)):
        f = s.download(p, report_id, fmt)
        return Response(content=bytes(f["content"]), media_type=f["content_type"], headers={"Content-Disposition": f'attachment; filename="{f["filename"]}"', "X-Content-SHA256": f["sha256"],
                                                                                             "Cache-Control": "private, no-store"})

    @router.post("/v1/reports/weekly-revenue/requests", status_code=202)
    def run(body: RunBody, response: Response, p: Principal = Depends(require(*RUN_ROLES)), s: ReportService = Depends(reports)):
        request_row, created = s.request_run(p, body.week_start)
        if not created:
            response.status_code = 200               # une demande est déjà en cours pour cette semaine : renvoyée telle quelle, aucune seconde demande
        return {**request_row, "already_in_flight": not created}

    return router

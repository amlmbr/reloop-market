"""Routes /v1/assistant/reports* : génération, consultation et téléchargement des rapports. Les chiffres sont calculés par le serveur avec les droits de l'appelant ;
un rapport n'est lisible que par son auteur ; seuls les fichiers RELUS après génération sont téléchargeables."""
from __future__ import annotations

import uuid
from typing import Callable

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response

from ..schemas.assistant import ReportCreate
from ..security.dependencies import Caller
from ..services import report_service

REPORT_ROLES = ("admin", "analyst", "logistics", "sales", "catalog_manager")
SHARED_READERS = frozenset({"admin", "analyst"})      # lecteurs des rapports d'automatisation (ils lisent toutes les sources du rapport)
MEDIA = {"json": "application/json", "csv": "text/csv; charset=utf-8", "md": "text/markdown; charset=utf-8", "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}


def build_reports_router(require: Callable) -> APIRouter:
    router = APIRouter()

    @router.post("/v1/assistant/reports")
    async def create_report(body: ReportCreate, request: Request, response: Response, c: Caller = Depends(require(*REPORT_ROLES))):
        st = request.app.state
        period = body.period
        if body.kind == "on_demand" and not period and not (body.start and body.end):
            period = (await st.repo.get_preferences(c.sub, "staff")).get("report_period")        # préférence EXPLICITE de l'utilisateur, jamais déduite
            if not period:
                raise HTTPException(422, "période requise : period ou start et end (ou une préférence report_period)")
        from ..exceptions import ToolError
        try:
            rep = await report_service.generate_and_store(st.agent.gateway, st.repo, c.sub, c.token, body.kind, period, filters={"status": body.status}, start=body.start, end=body.end,
                                                          sections=tuple(body.sections), formats=tuple(body.formats), correlation_id=request.state.correlation_id)
        except ToolError as e:
            raise HTTPException(422, str(e)) from e
        response.status_code = 201 if rep.pop("created", True) else 200
        if response.status_code == 201:
            response.headers["Location"] = f"/v1/assistant/reports/{rep['id']}"
        return rep

    @router.get("/v1/assistant/reports")
    async def list_reports(request: Request, limit: int = Query(30, ge=1, le=100), c: Caller = Depends(require(*REPORT_ROLES))):
        return {"items": await request.app.state.repo.list_reports(c.sub, limit, bool(c.roles & SHARED_READERS))}

    @router.get("/v1/assistant/reports/{rid}")
    async def get_report(rid: uuid.UUID, request: Request, c: Caller = Depends(require(*REPORT_ROLES))):
        rep = await request.app.state.repo.get_report(c.sub, str(rid), bool(c.roles & SHARED_READERS))
        if rep is None:
            raise HTTPException(404, "rapport introuvable")           # le rapport d'un autre utilisateur est introuvable, jamais « interdit »
        return rep

    @router.get("/v1/assistant/reports/{rid}/download")
    async def download(rid: uuid.UUID, request: Request, format: str = Query(pattern="^(json|csv|md|xlsx)$"), c: Caller = Depends(require(*REPORT_ROLES))):
        f = await request.app.state.repo.get_report_file(c.sub, str(rid), format, bool(c.roles & SHARED_READERS))
        if f is None:
            raise HTTPException(404, "fichier introuvable ou non vérifié")
        return Response(bytes(f["content"]), media_type=MEDIA[format], headers={"Content-Disposition": f'attachment; filename="rapport-{str(rid)[:8]}.{format}"', "X-Content-SHA256": f["sha256"],
                                                                                 "Cache-Control": "no-store"})

    return router

"""Routes /v1/repairers et /v1/repairs/{id}/assignment : annuaire des réparateurs partenaires, rapprochement avec un dossier, contact et suivi (ADR-044).

Pas de POST : la création est un PUT avec l'identifiant choisi par l'appelant (rejouable sans doublon) ; contacter un réparateur est un PUT sur le dossier (même réparateur = même intervention)."""
from __future__ import annotations

import uuid
from typing import Callable

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse

from ..schemas.repair import AVAILABILITIES, AssignBody, AssignmentStatusBody, AvailabilityBody, RepairerInput
from ..security.viewer import Viewer
from ..services.repairer_service import RepairerService

READERS = ("customer", "sales", "admin", "logistics", "analyst")
STAFF_READERS = ("sales", "admin", "logistics", "analyst")
WRITERS = ("sales", "admin")


def svc(request: Request) -> RepairerService:
    return request.app.state.repairers


def cid(request: Request) -> str:
    return request.state.correlation_id


def build_repairers_router(require: Callable) -> APIRouter:
    router = APIRouter()

    @router.get("/v1/repairers")
    def list_(sector: str | None = Query(None, pattern=r"^[A-Z][A-Z0-9_]{1,39}$"), category: str | None = Query(None, pattern=r"^(PUMP|ELECTRONIC_BOARD|MOTOR|SENSOR|ACCESSORY)$"),
              availability: str | None = Query(None), active: bool | None = Query(None), q: str | None = Query(None, max_length=80),
              page: int = Query(1, ge=1), page_size: int = Query(50, ge=1, le=100), v: Viewer = Depends(require(*READERS)), s: RepairerService = Depends(svc)):
        if availability is not None and availability not in AVAILABILITIES:
            raise HTTPException(422, f"availability : {', '.join(AVAILABILITIES)}")
        return s.list(v, sector, category, availability, active, q, page, page_size)

    @router.get("/v1/repairers/{rid}")
    def get(rid: uuid.UUID, v: Viewer = Depends(require(*STAFF_READERS)), s: RepairerService = Depends(svc)):
        return s.get(v, rid)

    @router.put("/v1/repairers/{rid}")
    def upsert(rid: uuid.UUID, body: RepairerInput, v: Viewer = Depends(require(*WRITERS)), s: RepairerService = Depends(svc)):
        status, out = s.upsert(v, rid, body.model_dump())
        return JSONResponse(out, status_code=status, headers={"Location": f"/v1/repairers/{rid}"} if status == 201 else None)

    @router.put("/v1/repairers/{rid}/availability")
    def availability(rid: uuid.UUID, body: AvailabilityBody, v: Viewer = Depends(require(*WRITERS)), s: RepairerService = Depends(svc)):
        return s.set_availability(v, rid, body.availability)

    @router.get("/v1/repairs/{rid}/repairer-suggestions")
    def suggestions(rid: uuid.UUID, v: Viewer = Depends(require(*STAFF_READERS)), s: RepairerService = Depends(svc)):
        return s.suggestions(v, rid)

    @router.put("/v1/repairs/{rid}/assignment")
    def assign(rid: uuid.UUID, body: AssignBody, request: Request, v: Viewer = Depends(require(*WRITERS)), s: RepairerService = Depends(svc)):
        status, out = s.assign(v, rid, body.repairer_id, body.note, cid(request))
        return JSONResponse(out, status_code=status)

    @router.put("/v1/repairs/{rid}/assignment/status")
    def transition(rid: uuid.UUID, body: AssignmentStatusBody, request: Request, v: Viewer = Depends(require(*WRITERS)), s: RepairerService = Depends(svc)):
        return s.transition(v, rid, body.status, body.note, cid(request))

    return router

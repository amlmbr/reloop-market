"""Routes /v1/repairs : demandes de réparation, propositions et décisions. La recommandation a son propre routeur (recommendations.py)."""
from __future__ import annotations

import uuid
from typing import Callable

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from fastapi.responses import JSONResponse

from ..schemas.repair import STATUSES, URGENCIES, CancelBody, CompleteBody, RepairCreate
from ..security.viewer import Viewer
from ..services.repair_service import RepairService

CUSTOMER_OR_DECIDER = ("customer", "sales", "admin")
READERS = ("customer", "sales", "admin", "logistics", "analyst")


def svc(request: Request) -> RepairService:
    return request.app.state.service


def cid(request: Request) -> str:
    return request.state.correlation_id


def build_repairs_router(require: Callable) -> APIRouter:
    router = APIRouter()

    @router.get("/v1/repairs/equipment-models")
    def equipment_models(_: Viewer = Depends(require(*READERS)), s: RepairService = Depends(svc)) -> list[dict]:
        return s.equipment_models()

    @router.post("/v1/repairs", status_code=201)
    def create(body: RepairCreate, request: Request, idem: str = Header(alias="Idempotency-Key", min_length=8, max_length=100),
               v: Viewer = Depends(require(*CUSTOMER_OR_DECIDER)), s: RepairService = Depends(svc)):
        status, out = s.create(v, body.model_dump(), idem, cid(request))
        headers = {"Location": f"/v1/repairs/{out['id']}"} if status == 201 else None
        return JSONResponse(out, status_code=status, headers=headers)

    @router.get("/v1/repairs")
    def list_(status: str | None = Query(None), page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100), urgency: str | None = Query(None),
              overdue: bool = Query(False), sort: str | None = Query(None), v: Viewer = Depends(require(*READERS)), s: RepairService = Depends(svc)):
        if status is not None and status not in STATUSES:
            raise HTTPException(422, f"status : {', '.join(STATUSES)}")
        if urgency is not None and urgency not in URGENCIES:
            raise HTTPException(422, f"urgency : {', '.join(URGENCIES)}")
        if sort not in (None, "created", "priority"):
            raise HTTPException(422, "sort : created, priority")
        return s.list(v, status, page, page_size, urgency, overdue, sort)

    @router.get("/v1/repairs/{rid}")
    def get(rid: uuid.UUID, v: Viewer = Depends(require(*READERS)), s: RepairService = Depends(svc)):
        return s.detail(rid, v)

    @router.post("/v1/repairs/{rid}/match")
    def rematch(rid: uuid.UUID, request: Request, v: Viewer = Depends(require(*CUSTOMER_OR_DECIDER)), s: RepairService = Depends(svc)):
        s._decider(v)
        s.run_matching(rid, v, cid(request))
        return s.detail(rid, v)

    @router.post("/v1/repairs/{rid}/proposals/{pid}/accept")
    def accept(rid: uuid.UUID, pid: uuid.UUID, request: Request, idem: str = Header(alias="Idempotency-Key", min_length=8, max_length=100),
               v: Viewer = Depends(require(*CUSTOMER_OR_DECIDER)), s: RepairService = Depends(svc)):
        return s.accept(rid, pid, v, idem, cid(request))

    @router.post("/v1/repairs/{rid}/proposals/{pid}/reject")
    def reject(rid: uuid.UUID, pid: uuid.UUID, v: Viewer = Depends(require(*CUSTOMER_OR_DECIDER)), s: RepairService = Depends(svc)):
        return s.reject(rid, pid, v)

    @router.post("/v1/repairs/{rid}/cancel")
    def cancel(rid: uuid.UUID, request: Request, body: CancelBody | None = None, v: Viewer = Depends(require(*CUSTOMER_OR_DECIDER)), s: RepairService = Depends(svc)):
        return s.cancel(rid, v, body.reason if body else None, cid(request))

    @router.post("/v1/repairs/{rid}/complete")
    def complete(rid: uuid.UUID, request: Request, body: CompleteBody | None = None, v: Viewer = Depends(require("admin", "logistics")), s: RepairService = Depends(svc)):
        return s.complete(rid, v, body.installed_on if body else None, cid(request))

    return router

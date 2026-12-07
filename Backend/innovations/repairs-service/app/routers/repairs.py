"""Routes /v1/repairs/* et /v1/recommendations : demandes de réparation, propositions, aide à la décision (A5, A8) et recommandations de pièces (A4)."""
from __future__ import annotations

import uuid
from typing import Callable

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from fastapi.responses import JSONResponse

from ..schemas.repair import STATUSES, CancelBody, CompleteBody, RepairCreate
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
    def list_(status: str | None = Query(None), page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100),
              v: Viewer = Depends(require(*READERS)), s: RepairService = Depends(svc)):
        if status is not None and status not in STATUSES:
            raise HTTPException(422, f"status : {', '.join(STATUSES)}")
        return s.list(v, status, page, page_size)

    # Aide à la décision (extensions A5 et A8) : lecture seule, réservée au personnel (pas aux clients).
    @router.get("/v1/repairs/recommendations/purchases")
    def purchases(budget_cents: int = Query(..., ge=0, le=20_000_000, description="budget d'achat disponible, en centimes"),
                  cost_ratio: float = Query(1.0, ge=0.1, le=2.0, description="coût d'achat estimé = prix catalogue × ce ratio (hypothèse)"),
                  parts: str = Query("single", pattern="^(single|multi)$", description="single : une pièce par dossier (défaut) ; multi : pièces complémentaires prises en compte (allocation exacte)"),
                  v: Viewer = Depends(require("admin", "sales", "analyst", "logistics")), s: RepairService = Depends(svc)):
        return s.purchase_plan(v, budget_cents, cost_ratio, multipart=(parts == "multi"))

    @router.get("/v1/repairs/recommendations/forecast")
    def forecast(weeks: int = Query(12, ge=4, le=26), v: Viewer = Depends(require("admin", "sales", "analyst", "logistics")), s: RepairService = Depends(svc)):
        return s.forecast(v, weeks)

    # Recommandations de pièces (A4, V1 contenu + règles). Éligibilité stricte d'abord ; le score n'est pas une probabilité de compatibilité.
    @router.get("/v1/recommendations")
    def recommendations(context: str = Query(..., pattern="^(repair|workshop|similar)$"), repair_id: uuid.UUID | None = Query(None), product_id: int | None = Query(None, ge=1),
                        equipment_model: str | None = Query(None, max_length=120), category: str | None = Query(None, pattern="^(PUMP|ELECTRONIC_BOARD|MOTOR|SENSOR|ACCESSORY)$"),
                        budget_cents: int | None = Query(None, ge=1, le=20_000_000), limit: int = Query(10, ge=1, le=20),
                        v: Viewer = Depends(require(*READERS)), s: RepairService = Depends(svc)):
        if context == "similar" and product_id is None:
            raise HTTPException(422, "`similar` exige product_id")
        return s.recommendations(v, context, repair_id, product_id, equipment_model, category, budget_cents, limit)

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

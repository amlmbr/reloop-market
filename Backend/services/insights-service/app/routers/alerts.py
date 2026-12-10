"""Routes /v1/alert-incidents et /v1/alert-subscriptions : centre d'alertes (ADR-033). Droits par rôle vérifiés ici ET par incident dans AlertService ; la logique est dans le service."""
from __future__ import annotations

from typing import Callable

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request

from ..schemas.alerts import ActiveBody, AssignBody, CommentBody, DeferBody, DismissBody, SubscriptionBody
from ..security import Principal
from ..services.alert_rules import ALERT_TYPES, HANDLING
from ..services.alert_service import AlertService

READERS = ("admin", "logistics", "analyst")
HANDLERS = ("admin", "logistics")


def alerts(request: Request) -> AlertService:
    if getattr(request.app.state, "alerts", None) is None:
        raise HTTPException(503, "le centre d'alertes n'est pas disponible (base d'écriture injoignable)")
    return AlertService(request.app.state.alerts)


def build_alerts_router(require: Callable) -> APIRouter:
    router = APIRouter()

    @router.get("/v1/alert-incidents")
    def list_(state: str | None = Query(None, pattern="^(open|resolved)$"), handling: str | None = Query(None), type: str | None = Query(None), severity: str | None = Query(None, pattern="^(INFO|WARNING|CRITICAL)$"),
              q: str | None = Query(None, max_length=100), page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100),
              p: Principal = Depends(require(*READERS)), s: AlertService = Depends(alerts)):
        if handling is not None and handling not in HANDLING:
            raise HTTPException(422, f"handling : {', '.join(HANDLING)}")
        if type is not None and type not in ALERT_TYPES:
            raise HTTPException(422, f"type : {', '.join(ALERT_TYPES)}")
        return s.list(p, state, handling, type, severity, q, page, page_size)

    @router.get("/v1/alert-incidents/{incident_id}")
    def get(incident_id: int, p: Principal = Depends(require(*READERS)), s: AlertService = Depends(alerts)):
        return s.detail(p, incident_id)

    @router.post("/v1/alert-incidents/{incident_id}/acknowledge")
    def acknowledge(incident_id: int, p: Principal = Depends(require(*HANDLERS)), s: AlertService = Depends(alerts)):
        return s.acknowledge(p, incident_id)

    @router.post("/v1/alert-incidents/{incident_id}/assign")
    def assign(incident_id: int, body: AssignBody, p: Principal = Depends(require(*HANDLERS)), s: AlertService = Depends(alerts)):
        return s.assign(p, incident_id, body.assignee, body.team)

    @router.post("/v1/alert-incidents/{incident_id}/comment")
    def comment(incident_id: int, body: CommentBody, idem: str | None = Header(default=None, alias="Idempotency-Key", min_length=8, max_length=100),
                p: Principal = Depends(require(*HANDLERS)), s: AlertService = Depends(alerts)):
        return s.comment(p, incident_id, body.text, idem)

    @router.post("/v1/alert-incidents/{incident_id}/defer")
    def defer(incident_id: int, body: DeferBody, p: Principal = Depends(require(*HANDLERS)), s: AlertService = Depends(alerts)):
        return s.defer(p, incident_id, body.until, body.reason)

    @router.post("/v1/alert-incidents/{incident_id}/dismiss")
    def dismiss(incident_id: int, body: DismissBody, p: Principal = Depends(require(*HANDLERS)), s: AlertService = Depends(alerts)):
        return s.dismiss(p, incident_id, body.reason)

    @router.get("/v1/alert-subscriptions")
    def subscriptions(_: Principal = Depends(require("admin")), s: AlertService = Depends(alerts)):
        return s.subscriptions()

    @router.post("/v1/alert-subscriptions", status_code=201)
    def subscribe(body: SubscriptionBody, p: Principal = Depends(require("admin")), s: AlertService = Depends(alerts)):
        return s.subscribe(p, body)

    @router.put("/v1/alert-subscriptions/{sub_id}/active")
    def set_active(sub_id: int, body: ActiveBody, _: Principal = Depends(require("admin")), s: AlertService = Depends(alerts)):
        return s.set_active(sub_id, body.active)

    return router

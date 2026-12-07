"""Routes /v1/assistant/automations* : état des automatisations, historique des exécutions et déclenchement manuel (administrateur).
Le déclenchement manuel utilise les droits de l'administrateur qui le demande ; l'ordonnanceur utilise l'identité de service configurée (NOT_CONFIGURED sinon)."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Callable

from fastapi import APIRouter, Depends, HTTPException, Request

from ..security.dependencies import Caller
from ..services import automations as A

READERS = ("admin", "analyst")


def build_automations_router(require: Callable) -> APIRouter:
    router = APIRouter()
    P = "/v1/assistant/automations"

    @router.get(P)
    async def status(request: Request, _: Caller = Depends(require(*READERS))):
        st = request.app.state
        runs = await st.repo.list_automation_runs(30)
        now = datetime.now(timezone.utc)
        return {"identity": st.identity.state(), "scheduler": {"running": st.identity.configured, "tick_seconds": st.settings.automation_tick_seconds, "report_hour_paris": st.settings.automation_report_hour},
                "automations": [{"name": n, "description": A.DEFINITIONS[n], "last_run": next((r for r in runs if r["automation"] == n), None)} for n in A.NAMES],
                "due_windows": [{"automation": w["automation"], "window": w["window"]} for w in A.due_windows(now, st.settings.automation_report_hour)],
                "runs": runs, "sending": "non fournie : les rapports sont générés, jamais envoyés (aucun e-mail ni webhook dans cette version)"}

    @router.post(P + "/run")
    async def run_now(request: Request, c: Caller = Depends(require("admin"))):
        """Exécute maintenant les fenêtres échues et l'événement « stock sous seuil » avec VOS droits ; idempotent : une fenêtre déjà traitée est ignorée."""
        st = request.app.state
        try:
            res = await A.tick(st.repo, st.agent.gateway, c.token, datetime.now(timezone.utc), st.settings.automation_report_hour, f"manual:{c.username}")
        except Exception as e:  # noqa: BLE001
            raise HTTPException(502, f"exécution impossible : {type(e).__name__}") from e
        return {"initiator": c.username, "results": res}

    return router

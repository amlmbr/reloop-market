"""Préférences EXPLICITES de l'utilisateur (langue, période et format de rapport par défaut, niveau de détail) : séparées de l'historique de conversation, lisibles et SUPPRIMABLES.
Une préférence n'est jamais déduite d'une conversation ; elle est propre au propriétaire ET au public (personnel / client)."""
from __future__ import annotations

from typing import Callable

from fastapi import APIRouter, Depends, Query, Request

from ..schemas.assistant import PreferenceBody
from ..security.dependencies import Caller

STAFF = ("admin", "catalog_manager", "analyst", "logistics", "sales")


def build_preferences_router(require: Callable) -> APIRouter:
    router = APIRouter()

    def mount(prefix: str, audience: str, roles: tuple[str, ...]) -> None:
        @router.get(prefix)
        async def get_prefs(request: Request, c: Caller = Depends(require(*roles))):
            return {"preferences": await request.app.state.repo.get_preferences(c.sub, audience)}

        @router.put(prefix)
        async def put_pref(body: PreferenceBody, request: Request, c: Caller = Depends(require(*roles))):
            await request.app.state.repo.set_preference(c.sub, audience, body.key, body.value)
            return {"preferences": await request.app.state.repo.get_preferences(c.sub, audience)}

        @router.delete(prefix)
        async def delete_prefs(request: Request, key: str | None = Query(default=None, pattern="^(language|report_period|report_format|detail_level)$"), c: Caller = Depends(require(*roles))):
            n = await request.app.state.repo.delete_preference(c.sub, audience, key)
            return {"deleted": n, "preferences": await request.app.state.repo.get_preferences(c.sub, audience)}

    mount("/v1/assistant/preferences", "staff", STAFF)
    mount("/v1/customer-assistant/preferences", "customer", ("customer",))
    return router

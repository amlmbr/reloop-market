"""Routes /v1/assistant/* : état des fournisseurs, chat (tâches asynchrones), conversations, catalogue de routes d'interface, accusés d'actions.
Ces routes contrôlent le droit, valident l'entrée et délèguent à ConversationService ; aucune règle métier ici."""
from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timezone
from typing import Callable

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response

from ..core import metrics as M
from ..services.language import normalize_ui
from ..schemas.assistant import AckBody, ChatBody
from ..security.dependencies import Caller
from ..services import ui_routes
from ..services.conversation_service import ConversationService

ASSISTANT_ROLES = ("admin", "catalog_manager", "analyst", "logistics", "sales")


def conversations_service(request: Request) -> ConversationService:
    s = request.app.state
    return ConversationService(s.repo, s.runner, s.agent)


def build_assistant_router(require: Callable) -> APIRouter:
    router = APIRouter()

    # ------------------------------------------------------------------ état des fournisseurs
    @router.get("/v1/assistant/status")
    async def status(request: Request, _: Caller = Depends(require(*ASSISTANT_ROLES))):
        st = await request.app.state.router.state()
        for name in ("azure", "local"):
            M.PROVIDER_STATE.labels(name).set(1 if st[name].get("ready") or st[name]["state"] == "READY" else 0)
        corpus, registry, settings = request.app.state.corpus, request.app.state.registry, request.app.state.settings
        return {**st, "corpus": {"available": corpus.available, "version": corpus.version, "retrieval": f"sémantique (embeddings {corpus.embedder.model}), repli sur les mots-clés" if corpus.embedder else "lexical (aucun modèle d'embedding configuré)",
                "writer": settings.rag_model or None},
                "tools": sorted(registry), "retention_days": settings.retention_days, "checked_at": datetime.now(timezone.utc).isoformat(),
                "limits": ["Azure/Foundry n'est déclaré prêt qu'après un appel réussi sur un déploiement réellement configuré",
                           "streaming non implémenté : la progression est lue par interrogation de la tâche", "embeddings, OCR et prévision ne sont pas fournis par le modèle local"]}

    def probe_local(request: Request) -> dict:
        local = request.app.state.router.local
        if not hasattr(local, "probe"):
            raise HTTPException(404, "sonde indisponible")
        asyncio.create_task(local.probe())
        return {"accepted": True, "note": "test de capacités lancé en tâche de fond (jusqu'à plusieurs minutes à froid) ; résultat dans /v1/assistant/status"}

    @router.post("/v1/assistant/providers/{name}/probe", status_code=202)
    async def probe_provider(name: str, request: Request, _: Caller = Depends(require("admin"))):
        """Test RÉEL des capacités d'un fournisseur, local compris (réponse en français, appel d'outil typé) : seul son résultat autorise à déclarer l'appel d'outils pour ce fournisseur."""
        if name == "local":
            return probe_local(request)
        ex = next((e for e in request.app.state.router.extras if e.name == name), None)
        if ex is None or not hasattr(ex.provider, "probe"):
            raise HTTPException(404, "fournisseur inconnu ou sans sonde")
        h = await ex.provider.health()
        if not h.configured:
            raise HTTPException(409, f"fournisseur non configuré : {h.detail}")
        asyncio.create_task(ex.provider.probe())
        return {"accepted": True, "provider": name, "note": "sonde lancée en tâche de fond ; résultat dans /v1/assistant/status (extras)"}

    @router.get("/v1/assistant/observability/llm")
    async def llm_observability(request: Request, hours: int = 24, _: Caller = Depends(require("admin", "analyst"))):
        """Synthèse des appels aux modèles : fournisseur réel, issues, délais, jetons rapportés, cache fournisseur mesuré, bascules, états des tâches. Jamais de contenu ni de secret."""
        if not 1 <= hours <= 720:
            raise HTTPException(422, "hours : 1 à 720")
        return await request.app.state.repo.llm_stats(hours)

    # ------------------------------------------------------------------ conversations et tâches
    @router.post("/v1/assistant/chat", status_code=202)
    async def chat(body: ChatBody, idem: str | None = Header(default=None, alias="Idempotency-Key", min_length=8, max_length=100),
                   accept_language: str | None = Header(default=None, alias="Accept-Language"),
                   c: Caller = Depends(require(*ASSISTANT_ROLES)), s: ConversationService = Depends(conversations_service)):
        M.QUERIES.labels("staff").inc()
        return await s.chat(c, body.message, str(body.conversation_id) if body.conversation_id else None, idem, body.ui_language or normalize_ui(accept_language))

    @router.get("/v1/assistant/tasks/{tid}")
    async def get_task(tid: uuid.UUID, c: Caller = Depends(require(*ASSISTANT_ROLES)), s: ConversationService = Depends(conversations_service)):
        return await s.get_task(c, str(tid))

    @router.post("/v1/assistant/tasks/{tid}/resume", status_code=202)
    async def resume_task(tid: uuid.UUID, c: Caller = Depends(require(*ASSISTANT_ROLES)), s: ConversationService = Depends(conversations_service)):
        return await s.resume_task(c, str(tid))

    @router.post("/v1/assistant/tasks/{tid}/cancel")
    async def cancel_task(tid: uuid.UUID, c: Caller = Depends(require(*ASSISTANT_ROLES)), s: ConversationService = Depends(conversations_service)):
        return await s.cancel_task(c, str(tid))

    @router.get("/v1/assistant/conversations")
    async def conversations(c: Caller = Depends(require(*ASSISTANT_ROLES)), s: ConversationService = Depends(conversations_service)):
        return await s.conversations(c)

    @router.get("/v1/assistant/conversations/{cid}")
    async def conversation(cid: uuid.UUID, c: Caller = Depends(require(*ASSISTANT_ROLES)), s: ConversationService = Depends(conversations_service)):
        return await s.conversation(c, str(cid))

    @router.delete("/v1/assistant/conversations/{cid}", status_code=204)
    async def delete_conversation(cid: uuid.UUID, c: Caller = Depends(require(*ASSISTANT_ROLES)), s: ConversationService = Depends(conversations_service)):
        await s.delete_conversation(c, str(cid))
        return Response(status_code=204)

    # ------------------------------------------------------------------ actions d'interface
    @router.get("/v1/assistant/ui-routes")
    async def routes_catalog(c: Caller = Depends(require(*ASSISTANT_ROLES))):
        return {"schema_version": "1", "routes": ui_routes.public_catalog(c.roles)}

    @router.post("/v1/assistant/actions/{aid}/ack")
    async def ack(aid: uuid.UUID, body: AckBody, c: Caller = Depends(require(*ASSISTANT_ROLES)), s: ConversationService = Depends(conversations_service)):
        return await s.ack_action(c, str(aid), body.state, body.detail)

    return router

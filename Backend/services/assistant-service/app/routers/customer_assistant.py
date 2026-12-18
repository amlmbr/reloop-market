"""Routes /v1/customer-assistant/* : assistant du FRONT-OFFICE, réservé au rôle `customer`.

Politique distincte de celle du personnel : mêmes mécanismes (tâches asynchrones, registre d'actions d'interface, accusés) mais
  * rôle exigé : `customer` seul (un rôle interne n'ouvre pas cet assistant et le client n'ouvre pas l'assistant interne : 403 de part et d'autre) ;
  * registre d'outils client uniquement, corpus public uniquement, routes d'interface de la boutique uniquement ;
  * conversations et tâches isolées par propriétaire (`sub` du jeton) ET par public ; l'identité ne vient jamais du corps de la requête ;
  * réponse épurée : ni fournisseur de modèle, ni détail technique (mode, route de bascule).
"""
from __future__ import annotations

import uuid
from typing import Callable

from ..core import metrics as M
from fastapi import APIRouter, Depends, Header, Request, Response

from ..services.language import normalize_ui
from ..schemas.assistant import AckBody, ChatBody
from ..security.dependencies import Caller
from ..services import ui_routes
from ..services.conversation_service import ConversationService

CUSTOMER_ROLES = ("customer",)
PUBLIC_RESULT_KEYS = ("text", "state", "sources", "actions", "limits", "mode")


def customer_conversations(request: Request) -> ConversationService:
    s = request.app.state
    return ConversationService(s.repo, s.runner, s.customer_agent, audience="customer")


def public_task(t: dict) -> dict:
    """Ce que le CLIENT voit d'une tâche : état, texte, sources, actions, limites. Jamais le modèle utilisé, les étapes techniques ni les résultats bruts d'outils."""
    res = t.get("result") or {}
    return {"id": t["id"], "conversation_id": t["conversation_id"], "state": t["state"], "created_at": t.get("created_at"), "updated_at": t.get("updated_at"),
            "error": t.get("error") if t["state"] in ("failed", "cancelled") else None, "result": {k: res[k] for k in PUBLIC_RESULT_KEYS if k in res} if res else None, "actions": t.get("actions", [])}


def build_customer_router(require: Callable) -> APIRouter:
    router = APIRouter()
    P = "/v1/customer-assistant"

    @router.get(f"{P}/status")
    async def status(request: Request, _: Caller = Depends(require(*CUSTOMER_ROLES))):
        st = await request.app.state.router.state()
        ready = bool(st["azure"].get("ready") or st["local"].get("ready"))
        return {"available": ready, "state": "READY" if ready else "UNAVAILABLE",
                "limits": ["l'assistant ne commande, ne paie et ne réserve rien à votre place", "prix et disponibilités sont lus à la date indiquée dans la réponse"]}

    @router.post(f"{P}/chat", status_code=202)
    async def chat(body: ChatBody, idem: str | None = Header(default=None, alias="Idempotency-Key", min_length=8, max_length=100),
                   accept_language: str | None = Header(default=None, alias="Accept-Language"),
                   c: Caller = Depends(require(*CUSTOMER_ROLES)), s: ConversationService = Depends(customer_conversations)):
        M.QUERIES.labels("customer").inc()
        return await s.chat(c, body.message, str(body.conversation_id) if body.conversation_id else None, idem, body.ui_language or normalize_ui(accept_language))

    @router.get(f"{P}/tasks/{{tid}}")
    async def get_task(tid: uuid.UUID, c: Caller = Depends(require(*CUSTOMER_ROLES)), s: ConversationService = Depends(customer_conversations)):
        return public_task(await s.get_task(c, str(tid)))

    @router.post(f"{P}/tasks/{{tid}}/resume", status_code=202)
    async def resume_task(tid: uuid.UUID, c: Caller = Depends(require(*CUSTOMER_ROLES)), s: ConversationService = Depends(customer_conversations)):
        return await s.resume_task(c, str(tid))

    @router.post(f"{P}/tasks/{{tid}}/cancel")
    async def cancel_task(tid: uuid.UUID, c: Caller = Depends(require(*CUSTOMER_ROLES)), s: ConversationService = Depends(customer_conversations)):
        return await s.cancel_task(c, str(tid))

    @router.get(f"{P}/conversations")
    async def conversations(c: Caller = Depends(require(*CUSTOMER_ROLES)), s: ConversationService = Depends(customer_conversations)):
        return await s.conversations(c)

    @router.get(f"{P}/conversations/{{cid}}")
    async def conversation(cid: uuid.UUID, c: Caller = Depends(require(*CUSTOMER_ROLES)), s: ConversationService = Depends(customer_conversations)):
        conv = await s.conversation(c, str(cid))
        return {"id": conv["id"], "title": conv.get("title"), "messages": [{"role": m["role"], "content": m["content"], "created_at": m.get("created_at")} for m in conv["messages"]]}

    @router.delete(f"{P}/conversations/{{cid}}", status_code=204)
    async def delete_conversation(cid: uuid.UUID, c: Caller = Depends(require(*CUSTOMER_ROLES)), s: ConversationService = Depends(customer_conversations)):
        await s.delete_conversation(c, str(cid))
        return Response(status_code=204)

    @router.get(f"{P}/ui-routes")
    async def routes_catalog(c: Caller = Depends(require(*CUSTOMER_ROLES))):
        return {"schema_version": "1", "routes": ui_routes.public_catalog(c.roles)}

    @router.post(f"{P}/actions/{{aid}}/ack")
    async def ack(aid: uuid.UUID, body: AckBody, c: Caller = Depends(require(*CUSTOMER_ROLES)), s: ConversationService = Depends(customer_conversations)):
        return await s.ack_action(c, str(aid), body.state, body.detail)

    return router

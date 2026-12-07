"""Routes /v1/assistant/proposals* : brouillons d'achat (A9). Création, soumission, approbation par une AUTRE personne, exécution SIMULÉE idempotente.
Ces routes contrôlent le droit, valident l'entrée et délèguent à ProposalService ; les règles (propriété, séparation des rôles, empreinte) sont dans le service."""
from __future__ import annotations

import uuid
from typing import Callable

from fastapi import APIRouter, Depends, Header, Request, Response

from ..schemas.assistant import ApproveBody, EditBody, NoteBody, ProposalCreate
from ..security.dependencies import Caller
from ..services import proposals as P
from ..services.proposal_service import ProposalService
from ..services.tools import ToolContext, prepare_purchase_proposal

PROPOSAL_READERS = ("admin", "sales", "logistics", "analyst")


def proposal_service(request: Request) -> ProposalService:
    return ProposalService(request.app.state.repo)


def tool_ctx(c: Caller, request: Request) -> ToolContext:
    return ToolContext(sub=c.sub, username=c.username, roles=c.roles, token=c.token, gateway=request.app.state.agent.gateway, corpus=request.app.state.corpus,
                       repo=request.app.state.repo, conversation_id="", task_id=uuid.uuid4().hex, settings=request.app.state.settings)


def build_proposals_router(require: Callable) -> APIRouter:
    router = APIRouter()

    @router.get("/v1/assistant/proposals")
    async def proposals(_: Caller = Depends(require(*PROPOSAL_READERS)), s: ProposalService = Depends(proposal_service)):
        return await s.list()

    @router.post("/v1/assistant/proposals", status_code=201)
    async def create_proposal(body: ProposalCreate, request: Request, response: Response, idem: str = Header(alias="Idempotency-Key", min_length=8, max_length=100), c: Caller = Depends(require(*P.CREATOR_ROLES))):
        ctx = tool_ctx(c, request)
        ctx.task_id = f"api-{c.sub}-{idem}"             # clé de création stable : un rejeu de la même demande ne crée pas un deuxième brouillon
        out = await prepare_purchase_proposal(ctx, {"budget_eur": body.budget_eur, "parts": body.parts})
        if out.data.get("proposal_id"):
            response.headers["Location"] = f"/v1/assistant/proposals/{out.data['proposal_id']}"
        return out.data

    @router.get("/v1/assistant/proposals/{pid}")
    async def proposal(pid: uuid.UUID, _: Caller = Depends(require(*PROPOSAL_READERS)), s: ProposalService = Depends(proposal_service)):
        return await s.get(str(pid))

    @router.post("/v1/assistant/proposals/{pid}/submit")
    async def submit(pid: uuid.UUID, c: Caller = Depends(require(*P.CREATOR_ROLES)), s: ProposalService = Depends(proposal_service)):
        return await s.submit(str(pid), c)

    @router.post("/v1/assistant/proposals/{pid}/approve")
    async def approve(pid: uuid.UUID, body: ApproveBody, c: Caller = Depends(require(*P.APPROVER_ROLES)), s: ProposalService = Depends(proposal_service)):
        return await s.approve(str(pid), c, body.version, body.content_hash)

    @router.post("/v1/assistant/proposals/{pid}/reject")
    async def reject(pid: uuid.UUID, body: NoteBody | None = None, c: Caller = Depends(require(*P.APPROVER_ROLES)), s: ProposalService = Depends(proposal_service)):
        return await s.reject(str(pid), c, body.note if body else None)

    @router.patch("/v1/assistant/proposals/{pid}")
    async def edit(pid: uuid.UUID, body: EditBody, c: Caller = Depends(require(*P.CREATOR_ROLES)), s: ProposalService = Depends(proposal_service)):
        return await s.edit(str(pid), c, body.remove_product_ids)

    @router.post("/v1/assistant/proposals/{pid}/execute")
    async def execute_proposal(pid: uuid.UUID, response: Response, idem: str = Header(alias="Idempotency-Key", min_length=8, max_length=100),
                               c: Caller = Depends(require(*P.EXECUTOR_ROLES)), s: ProposalService = Depends(proposal_service)):
        out, created = await s.execute(str(pid), c, idem)
        if not created:
            response.headers["Idempotent-Replay"] = "true"
        return out

    return router

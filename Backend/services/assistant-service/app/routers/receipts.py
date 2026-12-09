"""Routes /v1/assistant/receipts* : réceptions de stock (extraction, validation, exécution) et politique d'application automatique.
Ces routes contrôlent le droit, valident l'entrée et délèguent à ReceiptService ; les écritures partent vers le service Stock avec le jeton de l'appelant (droits, transactions et règles qualité de ce service)."""
from __future__ import annotations

import base64
import binascii
import uuid
from typing import Callable

from fastapi import APIRouter, Depends, HTTPException, Request, Response

from ..schemas.assistant import ReceiptCorrection, ReceiptLineRefs, ReceiptPolicyBody, ReceiptReject, ReceiptUpload
from ..security.dependencies import Caller
from ..services.receipt_service import ReceiptService

WRITERS = ("admin", "logistics")
READERS = ("admin", "logistics", "analyst")


def receipt_service(request: Request) -> ReceiptService:
    return ReceiptService(request.app.state.repo, request.app.state.agent.gateway)


def build_receipts_router(require: Callable) -> APIRouter:
    router = APIRouter()
    P = "/v1/assistant/receipts"

    @router.get(P)
    async def list_receipts(request: Request, _: Caller = Depends(require(*READERS))):
        return {"items": await request.app.state.repo.list_receipts(30)}

    @router.post(P)
    async def upload(body: ReceiptUpload, request: Request, response: Response, c: Caller = Depends(require(*WRITERS)), s: ReceiptService = Depends(receipt_service)):
        try:
            data = base64.b64decode(body.content, validate=True) if body.encoding == "base64" else body.content.encode("utf-8")
        except (binascii.Error, ValueError) as e:
            raise HTTPException(422, "contenu base64 invalide") from e
        out = await s.ingest(c, body.format, data, body.receipt_ref, body.name, body.review_only, request.state.correlation_id)
        response.status_code = 202 if out["validation"]["state"] != "done" else 200 if out["replayed"] else 201
        if response.status_code != 200:
            response.headers["Location"] = f"{P}/{out['id']}"
        return out

    @router.get(P + "/policy")
    async def get_policy(request: Request, _: Caller = Depends(require(*READERS))):
        return await request.app.state.repo.get_receipt_policy()

    @router.put(P + "/policy")
    async def set_policy(body: ReceiptPolicyBody, request: Request, c: Caller = Depends(require("admin"))):
        """Décision d'un administrateur : sans elle, AUCUNE application automatique (valeur par défaut : désactivée, aucun entrepôt autorisé)."""
        return await request.app.state.repo.set_receipt_policy(c.sub, body.model_dump())

    @router.get(P + "/{bid}")
    async def get_receipt(bid: uuid.UUID, _: Caller = Depends(require(*READERS)), s: ReceiptService = Depends(receipt_service)):
        return await s.view(str(bid))

    @router.post(P + "/{bid}/revalidate")
    async def revalidate(bid: uuid.UUID, c: Caller = Depends(require(*WRITERS)), s: ReceiptService = Depends(receipt_service)):
        return await s.revalidate(str(bid), c)

    @router.post(P + "/{bid}/apply")
    async def apply(bid: uuid.UUID, request: Request, body: ReceiptLineRefs | None = None, c: Caller = Depends(require(*WRITERS)), s: ReceiptService = Depends(receipt_service)):
        """Validation par une personne : applique les lignes valides (ou rejoue les lignes nommées). Rejouable sans risque : une ligne déjà écrite n'est jamais réécrite."""
        return await s.apply(str(bid), c, body.line_refs if body else None, request.state.correlation_id)

    @router.post(P + "/{bid}/cancel")
    async def cancel(bid: uuid.UUID, c: Caller = Depends(require(*WRITERS)), s: ReceiptService = Depends(receipt_service)):
        return await s.cancel(str(bid), c)

    @router.post(P + "/{bid}/lines/{line_ref}/reject")
    async def reject(bid: uuid.UUID, line_ref: str, body: ReceiptReject, c: Caller = Depends(require(*WRITERS)), s: ReceiptService = Depends(receipt_service)):
        return await s.reject_line(str(bid), line_ref, c, body.reason)

    @router.patch(P + "/{bid}/lines/{line_ref}")
    async def correct(bid: uuid.UUID, line_ref: str, body: ReceiptCorrection, c: Caller = Depends(require(*WRITERS)), s: ReceiptService = Depends(receipt_service)):
        return await s.correct_line(str(bid), line_ref, c, body.product_id, body.warehouse_id)

    return router

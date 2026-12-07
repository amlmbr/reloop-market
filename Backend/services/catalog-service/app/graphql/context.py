"""Contexte d'une requête GraphQL : identité validée, corrélation, service métier. Le jeton est exigé AVANT toute exécution (401)."""
from __future__ import annotations

import asyncio
import logging

from fastapi import HTTPException, Request
from graphql import GraphQLError
from strawberry.fastapi import BaseContext
from strawberry.types import Info

from ..clients.stock_grpc import StockGrpc
from ..core.config import Settings
from ..security import AuthError, Principal, TokenValidator
from ..services.catalog_service import CatalogService
from .loaders import availability_loader, compatible_loader

access_log = logging.getLogger("reloop.access")


class Context(BaseContext):
    def __init__(self, principal: Principal, correlation_id: str, service: CatalogService, max_page_size: int,
                 stock: StockGrpc | None = None, token: str = ""):
        super().__init__()
        self.principal, self.correlation_id, self.service, self.max_page_size = principal, correlation_id, service, max_page_size
        self.availability = availability_loader(stock, token, correlation_id)  # un chargeur par requête
        self.compatible = compatible_loader(service)


def fail(code: str, message: str, info: Info | None = None) -> GraphQLError:
    corr = info.context.correlation_id if info is not None else None
    return GraphQLError(message, extensions={"code": code, "correlation_id": corr})


def make_context_getter(validator: TokenValidator, settings: Settings):
    async def get_context(request: Request) -> Context:
        header = request.headers.get("authorization", "")
        scheme, _, token = header.partition(" ")
        cid = request.state.correlation_id
        if scheme.lower() != "bearer" or not token:
            access_log.warning("refus 401", extra={"event": "authn_denied", "reason": "jeton absent", "path": request.url.path, "correlation_id": cid})
            raise HTTPException(401, "authentification requise", headers={"WWW-Authenticate": "Bearer"})
        try:  # la résolution JWKS est bloquante : hors de la boucle d'événements
            principal: Principal = await asyncio.to_thread(validator.validate, token.strip())
        except AuthError as e:
            access_log.warning("refus 401", extra={"event": "authn_denied", "reason": str(e), "path": request.url.path, "correlation_id": cid})
            raise HTTPException(401, "jeton invalide ou expiré", headers={"WWW-Authenticate": 'Bearer error="invalid_token"'}) from e
        return Context(principal=principal, correlation_id=cid, service=request.app.state.service, max_page_size=settings.max_page_size,
                       stock=request.app.state.stock, token=token.strip())

    return get_context

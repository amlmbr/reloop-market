"""Droits par opération GraphQL (rôles du jeton validé). L'interface qui masque un bouton n'est jamais un contrôle de sécurité."""
from __future__ import annotations

import logging
from typing import Any

from graphql import GraphQLError
from strawberry.permission import BasePermission
from strawberry.types import Info

audit = logging.getLogger("reloop.audit")

READERS = ("admin", "catalog_manager", "analyst", "logistics", "sales", "customer", "service_account")
WRITERS = ("admin", "catalog_manager")


def has_role(*roles: str) -> type[BasePermission]:
    """Fabrique une permission Strawberry (une classe par jeu de rôles). Contrôle par opération (query/mutation)."""

    class HasRole(BasePermission):
        message = "Droit insuffisant pour cette opération"

        def has_permission(self, source: Any, info: Info, **kwargs: Any) -> bool:
            ctx = info.context
            ok = ctx.principal.has_any(*roles)
            if not ok:
                audit.warning("refus 403", extra={"event": "authz_denied", "sub": ctx.principal.subject,
                                                  "user": ctx.principal.username, "action": info.field_name,
                                                  "roles": sorted(ctx.principal.roles), "correlation_id": ctx.correlation_id})
            return ok

        def on_unauthorized(self) -> None:
            raise GraphQLError(self.message, extensions={"code": "FORBIDDEN"})

    return HasRole

"""Route GraphQL publique du catalogue : /v1/catalog/graphql (la gateway la route telle quelle ; le service est aussi joignable en interne).

Moteur : Strawberry GraphQL (`strawberry.fastapi.GraphQLRouter`) monté dans FastAPI.
"""
from __future__ import annotations

from typing import Any

import strawberry
from fastapi import Request
from strawberry.fastapi import GraphQLRouter

GRAPHQL_PREFIX = "/v1/catalog/graphql"


class CatalogGraphQLRouter(GraphQLRouter):
    async def process_result(self, request: Request, result: Any) -> dict:
        data = await super().process_result(request, result)
        cid = getattr(request.state, "correlation_id", None)
        for err in data.get("errors", []) or []:
            err.setdefault("extensions", {}).setdefault("correlation_id", cid)
        return data


def build_graphql_router(schema: strawberry.Schema, context_getter, enable_graphiql: bool) -> CatalogGraphQLRouter:
    return CatalogGraphQLRouter(schema, context_getter=context_getter, graphql_ide="graphiql" if enable_graphiql else None)

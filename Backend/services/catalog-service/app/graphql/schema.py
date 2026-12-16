"""Schéma exécutable du catalogue : Strawberry (types Python -> SDL) servi par FastAPI.

Le contrat approuvé est Backend/contracts/graphql/catalog.graphql ; le test tests/unit/test_validation_and_contract.py compare le SDL
exporté par ce schéma au contrat dans les deux sens (aucun changement cassant) : c'est le contrôle de dérive.
"""
from __future__ import annotations

import strawberry
from strawberry.extensions import MaxAliasesLimiter, MaxTokensLimiter, QueryDepthLimiter
from strawberry.schema.config import StrawberryConfig

from .mutations import Mutation
from .product_types import SCALAR_MAP
from .queries import Query


def build_schema(max_depth: int = 6) -> strawberry.Schema:
    return strawberry.Schema(query=Query, mutation=Mutation, config=StrawberryConfig(scalar_map=SCALAR_MAP), extensions=[
        lambda: QueryDepthLimiter(max_depth=max_depth), lambda: MaxAliasesLimiter(max_alias_count=15),
        lambda: MaxTokensLimiter(max_token_count=2000)])

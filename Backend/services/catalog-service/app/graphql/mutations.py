"""Mutations GraphQL (écriture) : réservées à admin et catalog_manager ; chaque mutation est contrôlée individuellement."""
from __future__ import annotations

import logging

import strawberry
from strawberry.types import Info

from .errors import guard
from .inputs import CreateProductInput, UpdateProductInput, dump_input
from .permissions import WRITERS, has_role
from .product_types import DeleteResult, Product, to_product

audit = logging.getLogger("reloop.audit")


@strawberry.type
class Mutation:
    @strawberry.mutation(permission_classes=[has_role(*WRITERS)])
    @guard
    async def create_product(self, info: Info, input: CreateProductInput) -> Product:
        d = await info.context.service.create(dump_input(input))
        audit.info("produit créé", extra={"event": "product_created", "product_id": d["product_id"], "sub": info.context.principal.subject,
                                          "correlation_id": info.context.correlation_id})
        return to_product(d)

    @strawberry.mutation(permission_classes=[has_role(*WRITERS)])
    @guard
    async def update_product(self, info: Info, product_id: int, input: UpdateProductInput) -> Product:
        data = dump_input(input)
        expected = data.pop("expected_version")
        return to_product(await info.context.service.update(product_id, data, expected))

    @strawberry.mutation(permission_classes=[has_role(*WRITERS)])
    @guard
    async def archive_product(self, info: Info, product_id: int, expected_version: int) -> Product:
        return to_product(await info.context.service.archive(product_id, expected_version))

    @strawberry.mutation(permission_classes=[has_role(*WRITERS)])
    @guard
    async def restore_product(self, info: Info, product_id: int, expected_version: int) -> Product:
        return to_product(await info.context.service.restore(product_id, expected_version))

    @strawberry.mutation(permission_classes=[has_role(*WRITERS)])
    @guard
    async def delete_draft_product(self, info: Info, product_id: int) -> DeleteResult:
        await info.context.service.delete_draft(product_id)
        return DeleteResult(product_id=product_id, deleted=True)

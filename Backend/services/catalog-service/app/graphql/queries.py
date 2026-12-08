"""Requêtes GraphQL (lecture). Les résolveurs contrôlent le droit, valident la pagination puis délèguent au service métier."""
from __future__ import annotations

from typing import Optional

import strawberry
from strawberry.types import Info

from .context import Context, fail
from .errors import guard
from .inputs import ProductFilter, dump_input
from .permissions import READERS, has_role
from .product_types import Product, ProductPage, ProductSort, to_product


def visible(d: dict, ctx: Context) -> bool:
    """Un client ne voit que les références publiées et actives ; il ne distingue pas « inexistant » de « non publié »."""
    return ctx.principal.is_internal or (d["lifecycle"] == "published" and d["status"] == "active")


@strawberry.type
class Query:
    @strawberry.field(permission_classes=[has_role(*READERS)])
    @guard
    async def products(self, info: Info, filter: Optional[ProductFilter] = None, sort: ProductSort = ProductSort.NAME_ASC,
                       page: int = 1, page_size: int = 20) -> ProductPage:
        ctx: Context = info.context
        if page < 1 or page_size < 1 or page_size > ctx.max_page_size:
            raise fail("VALIDATION_ERROR", f"page ≥ 1 et 1 ≤ pageSize ≤ {ctx.max_page_size}", info)
        f = dump_input(filter) if filter else {}
        customer_view = not ctx.principal.is_internal
        items, total = await ctx.service.list(f, sort.value, page, page_size, customer_view)
        return ProductPage(items=[to_product(d) for d in items], total=total, page=page, page_size=page_size)

    @strawberry.field(permission_classes=[has_role(*READERS)])
    @guard
    async def product(self, info: Info, product_id: int) -> Optional[Product]:
        ctx: Context = info.context
        d = await ctx.service.get(product_id)
        return to_product(d) if d is not None and visible(d, ctx) else None

    @strawberry.field(permission_classes=[has_role(*READERS)])
    @guard
    async def products_by_ids(self, info: Info, product_ids: list[int]) -> list[Product]:
        ctx: Context = info.context
        if len(product_ids) > ctx.max_page_size:
            raise fail("VALIDATION_ERROR", f"au plus {ctx.max_page_size} identifiants", info)
        return [to_product(d) for d in await ctx.service.get_many(product_ids) if visible(d, ctx)]

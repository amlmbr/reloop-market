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
        if d is None or (not ctx.principal.is_internal and (d["lifecycle"] != "published" or d["status"] != "active")):
            return None  # un client ne distingue pas « inexistant » de « non publié »
        return to_product(d)

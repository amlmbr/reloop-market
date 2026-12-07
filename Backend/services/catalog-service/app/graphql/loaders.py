"""DataLoaders du catalogue : tous les `availability` d'une requête GraphQL font UN appel gRPC, tous les `compatibleProducts` UNE requête MongoDB
(au lieu d'un accès par produit : N+1).

Un chargeur par requête HTTP : son cache ne survit pas à la requête et n'est jamais partagé entre deux appelants.
"""
from __future__ import annotations

from graphql import GraphQLError
from strawberry.dataloader import DataLoader

from ..clients.stock_grpc import BATCH_SIZE, StockGrpc
from ..exceptions import StockForbidden, StockUnavailable
from ..services.catalog_service import CatalogService
from .product_types import Availability, AvailabilityStatus, Product, to_product


def compatible_loader(service: CatalogService) -> DataLoader[tuple[int, tuple[str, ...]], list[Product]]:
    """Une requête MongoDB pour toutes les références d'une page, au lieu d'une par référence."""

    async def load(keys: list[tuple[int, tuple[str, ...]]]) -> list[list[Product]]:
        return [[to_product(d) for d in docs] for docs in await service.compatible_with(keys)]

    return DataLoader(load_fn=load)


def availability_loader(stock: StockGrpc | None, token: str, correlation_id: str) -> DataLoader[int, Availability]:
    async def load(product_ids: list[int]) -> list[Availability]:
        code, message = "STOCK_UNAVAILABLE", "disponibilité inconnue : stock injoignable"
        if stock is not None:
            try:
                found = await stock.availability(product_ids, token, correlation_id)
                return [Availability(quantity_available=found[i][0], status=AvailabilityStatus(found[i][1])) for i in product_ids]
            except StockForbidden:
                code, message = "FORBIDDEN", "Droit insuffisant pour lire la disponibilité"
            except (StockUnavailable, KeyError):
                pass
        raise GraphQLError(message, extensions={"code": code, "correlation_id": correlation_id})

    return DataLoader(load_fn=load, max_batch_size=BATCH_SIZE)

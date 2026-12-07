"""DataLoader de la disponibilité : le schéma réel est exécuté, seuls le service catalogue et le client gRPC sont remplacés par des doublures
qui COMPTENT les appels (la preuve du N+1 évité). Le même chemin sur les vrais conteneurs : tests/integration/services/test_catalog_availability.py."""
import asyncio
from datetime import datetime, timezone

from app.exceptions import StockUnavailable
from app.graphql.context import Context
from app.graphql.schema import build_schema
from app.security.tokens import Principal

NOW = datetime(2026, 12, 7, tzinfo=timezone.utc)
QUERY = "{ products(pageSize: 100) { items { productId availability { status quantityAvailable } } } }"


def document(pid: int) -> dict:
    return {"product_id": pid, "sku": f"RL-{pid}", "name": "p", "category": "pump", "description": "", "tags": [], "price_cents": 1, "currency": "EUR",
            "status": "active", "lifecycle": "published", "attributes": {}, "created_at": NOW, "updated_at": NOW, "version": 1}


class Products:
    def __init__(self, count: int):
        self.documents = [document(i) for i in range(1, count + 1)]

    async def list(self, flt, sort, page, page_size, customer_view):
        return self.documents, len(self.documents)


class Stock:
    def __init__(self, down: bool = False):
        self.calls, self.down = [], down

    async def availability(self, product_ids, token, correlation_id):
        self.calls.append((list(product_ids), token))
        if self.down:
            raise StockUnavailable("UNAVAILABLE")
        return {i: (i % 3, "OUT_OF_STOCK" if i % 3 == 0 else "LOW") for i in product_ids}


def run(query: str, products: int, stock):
    async def execute():
        context = Context(Principal(subject="s", roles=frozenset({"customer"})), "corr-1", Products(products), 100, stock=stock, token="jeton-appelant")
        return await build_schema().execute(query, context_value=context)

    return asyncio.run(execute())


def test_forty_products_cost_one_stock_call_with_the_callers_token():
    stock = Stock()
    result = run(QUERY, 40, stock)
    assert result.errors is None, result.errors
    assert stock.calls == [(list(range(1, 41)), "jeton-appelant")]
    items = result.data["products"]["items"]
    assert [i["availability"]["quantityAvailable"] for i in items[:3]] == [1, 2, 0] and items[2]["availability"]["status"] == "OUT_OF_STOCK"


def test_the_same_product_asked_twice_is_loaded_once():
    stock = Stock()
    result = run("{ a: products { items { availability { status } } } b: products { items { availability { quantityAvailable } } } }", 5, stock)
    assert result.errors is None and len(stock.calls) == 1 and stock.calls[0][0] == [1, 2, 3, 4, 5]


def test_a_query_without_availability_never_calls_the_stock():
    stock = Stock()
    assert run("{ products { items { sku } } }", 5, stock).errors is None and stock.calls == []


def test_unreachable_or_unconfigured_stock_is_unknown_never_zero():
    for stock in (Stock(down=True), None):
        result = run(QUERY, 3, stock)
        assert [i["availability"] for i in result.data["products"]["items"]] == [None, None, None]
        assert {e.extensions["code"] for e in result.errors} == {"STOCK_UNAVAILABLE"}

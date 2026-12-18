"""Désarchiver un produit (restoreProduct) sur la pile réelle : un produit archivé disparaît du catalogue public, « Restaurer » le rend de nouveau visible ; rejeu sans effet, version obsolète refusée, droits par rôle."""
import httpx
import pytest

from conftest import auth, tokens  # noqa: F401  (fixture `tokens`)
from test_orders_service import gql, make_product  # noqa: F401  (fixture make_product)

pytestmark = pytest.mark.integration
GATEWAY = "http://127.0.0.1:18081"
PRODUCT = "productId sku status lifecycle version"


def sku_of(pid: int, tokens) -> str:
    return gql(tokens["catalog_manager"], f"query($i:Int!){{ product(productId:$i){{ sku }} }}", {"i": pid})["data"]["product"]["sku"]


def public_has(sku: str) -> bool:
    r = httpx.get(f"{GATEWAY}/v1/catalog/public/products", params={"search": sku, "page_size": 24}, timeout=30)
    return any(i["sku"] == sku for i in r.json().get("items", []))


def test_an_archived_product_comes_back_to_the_public_catalogue_when_restored(tokens, make_product):
    pid = make_product(stock=3)
    sku = sku_of(pid, tokens)
    assert public_has(sku)
    v = gql(tokens["catalog_manager"], "query($i:Int!){ product(productId:$i){ version } }", {"i": pid})["data"]["product"]["version"]
    archived = gql(tokens["catalog_manager"], f"mutation($i:Int!,$v:Int!){{ archiveProduct(productId:$i, expectedVersion:$v){{ {PRODUCT} }} }}", {"i": pid, "v": v})["data"]["archiveProduct"]
    assert archived["status"] == "INACTIVE" and not public_has(sku)

    restore = f"mutation($i:Int!,$v:Int!){{ restoreProduct(productId:$i, expectedVersion:$v){{ {PRODUCT} }} }}"
    stale = gql(tokens["catalog_manager"], restore, {"i": pid, "v": v})                      # ancienne version : refusée
    assert stale.get("errors") and "version" in str(stale["errors"]).lower()
    ok = gql(tokens["catalog_manager"], restore, {"i": pid, "v": archived["version"]})["data"]["restoreProduct"]
    assert ok["status"] == "ACTIVE" and ok["lifecycle"] == "PUBLISHED" and ok["version"] == archived["version"] + 1
    assert public_has(sku), "le produit restauré est de nouveau visible au catalogue des clients"
    again = gql(tokens["catalog_manager"], restore, {"i": pid, "v": archived["version"]})["data"]["restoreProduct"]
    assert again["status"] == "ACTIVE" and again["version"] == ok["version"], "rejeu : déjà actif, rien ne change"


def test_only_catalogue_writers_may_restore(tokens, make_product):
    pid = make_product(stock=1)
    v = gql(tokens["catalog_manager"], "query($i:Int!){ product(productId:$i){ version } }", {"i": pid})["data"]["product"]["version"]
    gql(tokens["catalog_manager"], "mutation($i:Int!,$v:Int!){ archiveProduct(productId:$i, expectedVersion:$v){ status } }", {"i": pid, "v": v})
    for role in ("customer", "logistics", "analyst"):
        r = httpx.post(f"{GATEWAY}/v1/catalog/graphql", json={"query": "mutation($i:Int!,$v:Int!){ restoreProduct(productId:$i, expectedVersion:$v){ status } }", "variables": {"i": pid, "v": v + 1}},
                       headers=auth(tokens[role]), timeout=30)
        body = r.json()
        assert r.status_code in (401, 403) or body.get("errors"), role
        assert not (body.get("data") or {}).get("restoreProduct"), role

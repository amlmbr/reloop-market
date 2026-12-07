"""Champ GraphQL `availability` sur les services réels : mêmes chiffres que le REST, UN seul appel gRPC pour toute la page (DataLoader),
droits appliqués avec le jeton de l'appelant."""
import httpx

from conftest import CATALOG, INVENTORY, auth
from test_orders_service import make_product  # noqa: F401  (fixture réutilisée)

QUERY = "{ products(pageSize: 40) { items { productId availability { quantityAvailable status } } } }"


def graphql(token, query):
    r = httpx.post(CATALOG, json={"query": query}, headers=auth(token), timeout=30)
    assert r.status_code == 200, r.text
    return r.json()


def grpc_calls() -> float:
    text = httpx.get(f"{INVENTORY}/actuator/prometheus", timeout=30).text
    return sum(float(line.rsplit(" ", 1)[1]) for line in text.splitlines()
               if line.startswith("reloop_grpc_server_requests_seconds_count{") and '/BatchGetAvailability"' in line and 'status="OK"' in line)


def test_a_page_of_products_costs_one_grpc_call_and_matches_rest(tokens, make_product):
    for role in ("admin", "customer"):
        before = grpc_calls()
        body = graphql(tokens[role], QUERY)
        assert "errors" not in body, body["errors"][:2]
        items = body["data"]["products"]["items"]
        assert len(items) >= 30
        assert grpc_calls() - before == 1, "un seul appel groupé, quel que soit le nombre de produits"
        rest = httpx.get(f"{INVENTORY}/v1/availability", params={"product_ids": ",".join(str(i["productId"]) for i in items)},
                         headers=auth(tokens[role]), timeout=30)
        assert rest.status_code == 200, rest.text
        expected = {a["product_id"]: (a["quantity_available"], a["status"]) for a in rest.json()}
        assert {i["productId"]: (i["availability"]["quantityAvailable"], i["availability"]["status"]) for i in items} == expected


def test_availability_follows_the_real_stock(tokens, make_product):
    pid = make_product(stock=2)
    seen = graphql(tokens["customer"], f"{{ product(productId: {pid}) {{ availability {{ quantityAvailable status }} }} }}")
    assert seen["data"]["product"]["availability"] == {"quantityAvailable": 2, "status": "LOW"}, seen


def test_a_query_without_availability_does_not_call_the_stock(tokens):
    before = grpc_calls()
    graphql(tokens["admin"], "{ products(pageSize: 10) { items { sku } } }")
    assert grpc_calls() == before


def test_compatible_products_share_a_validated_model_and_never_include_the_product_itself(tokens):
    fields = "productId compatibility { equipmentModel validated }"
    body = graphql(tokens["customer"], f"{{ products(pageSize: 40) {{ items {{ {fields} compatibleProducts {{ {fields} }} }} }} }}")
    assert "errors" not in body, body["errors"][:2]

    def models(item):
        return {c["equipmentModel"] for c in item["compatibility"] if c["validated"]}

    items = body["data"]["products"]["items"]
    assert any(i["compatibleProducts"] for i in items), "le jeu de démonstration partage des modèles d'équipement entre références"
    for item in items:
        related = item["compatibleProducts"]
        assert len(related) <= 6 and item["productId"] not in {r["productId"] for r in related}
        assert all(models(item) & models(r) for r in related)

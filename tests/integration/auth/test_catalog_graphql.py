"""catalog-service de bout en bout : vrais jetons Keycloak (Authorization Code + PKCE, Client Credentials), vrai MongoDB.
Vérifie 401 / droits par opération GraphQL / isolation de la vue client / règles métier du catalogue."""
import logging
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

import kc
from app.core.config import Settings
from app.main import create_app
from common import env, mongo_client, mongo_port
from run_guard import new_sku, owned_sku_regex  # noqa: E402  (SKU marqué par l'identité de l'exécution : voir tests/run_guard.py)

PASSWORD = None


class FakeChecker:
    def __init__(self, ordered=False, boom=False):
        self.ordered, self.boom = ordered, boom

    async def is_product_ordered(self, product_id: int) -> bool:
        if self.boom:
            raise ConnectionError("orders-service injoignable")
        return self.ordered


def settings(**over) -> Settings:
    return Settings(mongo_port=mongo_port(), mongo_password=env("MONGO_CATALOG_SVC_PASSWORD"), issuer=kc.ISSUER,
                    jwks_url=f"{kc.OIDC}/certs", **over)


@pytest.fixture(scope="module")
def tokens():
    pw = kc.seed_password()
    t = {
        "admin": kc.login("reloop-admin-web", "admin.demo", pw),
        "catalog_manager": kc.login("reloop-admin-web", "catalog.demo", pw),
        "analyst": kc.login("reloop-admin-web", "analyst.demo", pw),
        "logistics": kc.login("reloop-admin-web", "logistics.demo", pw),
        "sales": kc.login("reloop-admin-web", "sales.demo", pw),
        "customer": kc.login("reloop-customer-web", "customer.a", pw),
    }
    out = {k: v.access_token for k, v in t.items()}
    out["service_account"] = kc.service_token()["access_token"]
    out["id_token"] = t["customer"].id_token
    return out


@pytest.fixture(scope="module")
def client():
    with TestClient(create_app(settings())) as c:
        yield c


@pytest.fixture(scope="module", autouse=True)
def cleanup_created():
    yield
    c = mongo_client("catalog_owner")
    try:
        c["reloop_catalog"].catalog.delete_many({"sku": {"$regex": owned_sku_regex()}})
    finally:
        c.close()


def gql(client, token, query, variables=None, headers=None):
    h = {"Authorization": f"Bearer {token}"} if token else {}
    h.update(headers or {})
    return client.post("/v1/catalog/graphql", json={"query": query, "variables": variables or {}}, headers=h)


def ok(resp):
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert "errors" not in body, body
    return body["data"]


def err(resp):
    assert resp.status_code == 200, resp.text
    errors = resp.json().get("errors")
    assert errors, resp.text
    return errors[0]


def sku() -> str:
    return new_sku("T")


PUMP = {"voltage": 230, "flow_rate": 150, "pressure": 15, "dimensions": {"length_mm": 100}}
CREATE = """mutation($i: CreateProductInput!){ createProduct(input:$i){ productId sku version lifecycle status } }"""
LIST = """query($f: ProductFilter, $s: ProductSort! = NAME_ASC, $p: Int! = 1, $n: Int! = 20){
  products(filter:$f, sort:$s, page:$p, pageSize:$n){ total page pageSize items{ productId sku name category priceCents status lifecycle } } }"""


def create(client, token, publish=False, **over):
    inp = {"sku": sku(), "name": "Pompe de test", "category": "PUMP", "priceCents": 5000, "attributes": PUMP, "publish": publish}
    inp.update(over)
    return gql(client, token, CREATE, {"i": inp})


# ---------------------------------------------------------------------------------------------------------------
# 401 : authentification
# ---------------------------------------------------------------------------------------------------------------
def test_no_token_is_401(client):
    r = gql(client, None, "{ products { total } }")
    assert r.status_code == 401 and r.headers["www-authenticate"].startswith("Bearer")


def test_garbage_token_is_401(client):
    assert gql(client, "pas-un-jeton", "{ products { total } }").status_code == 401


def test_tampered_signature_is_401(client, tokens):
    head, body, sig = tokens["admin"].split(".")
    bad = f"{head}.{body}.{('A' if sig[0] != 'A' else 'B') + sig[1:]}"
    assert gql(client, bad, "{ products { total } }").status_code == 401


def test_id_token_cannot_call_the_api(client, tokens):
    assert gql(client, tokens["id_token"], "{ products { total } }").status_code == 401


def test_valid_token_is_accepted(client, tokens):
    assert ok(gql(client, tokens["analyst"], "{ products { total } }"))["products"]["total"] >= 30


def test_x_user_and_x_roles_headers_are_ignored(client, tokens):
    r = gql(client, tokens["customer"], CREATE, {"i": {"sku": sku(), "name": "x", "category": "PUMP", "priceCents": 1, "attributes": PUMP}},
            headers={"X-User": "admin.demo", "X-Roles": "admin"})
    assert err(r)["extensions"]["code"] == "FORBIDDEN"


def test_401_is_logged_without_token_content(client, caplog):
    with caplog.at_level(logging.WARNING, logger="reloop.access"):
        gql(client, "eyJhbGciOi.secret.payload", "{ products { total } }")
    msgs = " ".join(r.getMessage() + str(getattr(r, "reason", "")) for r in caplog.records)
    assert "refus 401" in msgs and "secret.payload" not in msgs


# ---------------------------------------------------------------------------------------------------------------
# 403 : droits par opération (GraphQL → statut HTTP 200 + errors[].extensions.code)
# ---------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("role", ["admin", "catalog_manager", "analyst", "logistics", "sales", "customer", "service_account"])
def test_every_role_can_read_the_catalog(client, tokens, role):
    assert ok(gql(client, tokens[role], "{ products(pageSize: 1) { total } }"))["products"]["total"] > 0


@pytest.mark.parametrize("role", ["analyst", "logistics", "sales", "customer", "service_account"])
def test_roles_without_write_right_cannot_mutate(client, tokens, role, caplog):
    with caplog.at_level(logging.WARNING, logger="reloop.audit"):
        e = err(create(client, tokens[role]))
    assert e["extensions"]["code"] == "FORBIDDEN" and e["extensions"]["correlation_id"]
    assert any(getattr(r, "event", "") == "authz_denied" and getattr(r, "action", "") == "createProduct" and getattr(r, "sub", "") for r in caplog.records), "refus journalisé (sub, action, date)"


def test_analyst_cannot_update_archive_or_delete(client, tokens):
    for q in ("mutation{ updateProduct(productId:1001, input:{expectedVersion:1, name:\"x\"}){ productId } }",
              "mutation{ archiveProduct(productId:1001, expectedVersion:1){ productId } }",
              "mutation{ deleteDraftProduct(productId:1029){ deleted } }"):
        assert err(gql(client, tokens["analyst"], q))["extensions"]["code"] == "FORBIDDEN"
    d = ok(gql(client, tokens["admin"], "{ product(productId:1001){ version status name } }"))["product"]
    assert d["status"] == "ACTIVE" and d["version"] == 1, "le produit est resté intact"


@pytest.mark.parametrize("role", ["admin", "catalog_manager"])
def test_admin_and_catalog_manager_can_create(client, tokens, role):
    d = ok(create(client, tokens[role]))["createProduct"]
    assert d["productId"] > 1030 and d["lifecycle"] == "DRAFT" and d["version"] == 1


# ---------------------------------------------------------------------------------------------------------------
# Vue client : seulement publié + actif
# ---------------------------------------------------------------------------------------------------------------
def test_customer_sees_only_published_active_products(client, tokens):
    cust = ok(gql(client, tokens["customer"], LIST, {"n": 100}))["products"]
    assert cust["items"] and all(i["lifecycle"] == "PUBLISHED" and i["status"] == "ACTIVE" for i in cust["items"])
    internal = ok(gql(client, tokens["analyst"], LIST, {"n": 100}))["products"]
    assert internal["total"] > cust["total"], "brouillons et archivés réservés à l'équipe interne"


def test_customer_filters_cannot_widen_the_view(client, tokens):
    r = ok(gql(client, tokens["customer"], LIST, {"f": {"lifecycle": "DRAFT", "status": "INACTIVE"}}))["products"]
    assert r["total"] > 0 and all(i["lifecycle"] == "PUBLISHED" and i["status"] == "ACTIVE" for i in r["items"])


def test_customer_cannot_fetch_draft_or_archived_by_id(client, tokens):
    for pid in (1029, 1030, 1028):  # brouillons et produit archivé du jeu de données
        assert ok(gql(client, tokens["customer"], "query($i:Int!){ product(productId:$i){ productId } }", {"i": pid}))["product"] is None
        assert ok(gql(client, tokens["analyst"], "query($i:Int!){ product(productId:$i){ productId } }", {"i": pid}))["product"]["productId"] == pid


# ---------------------------------------------------------------------------------------------------------------
# Recherche, filtres, tri, pagination
# ---------------------------------------------------------------------------------------------------------------
def test_references_are_read_by_ids_in_one_query_with_the_same_visibility(client, tokens):
    new = lambda publish=False: ok(create(client, tokens["admin"], publish=publish))["createProduct"]["productId"]
    first = new(publish=True)
    second = new(publish=True)
    draft = new()
    query = "query($i: [Int!]!){ productsByIds(productIds: $i){ productId } }"
    asked = {"i": [second, draft, first, second, 999_999_999]}
    read = lambda role: [p["productId"] for p in ok(gql(client, tokens[role], query, asked))["productsByIds"]]
    assert read("customer") == [second, first]                      # ordre demandé, sans doublon ; brouillon et inconnu absents
    assert read("admin") == [second, draft, first]
    assert err(gql(client, tokens["customer"], query, {"i": list(range(1, 102))}))["extensions"]["code"] == "VALIDATION_ERROR"


def test_text_search_filter_sort_and_pagination(client, tokens):
    t = tokens["analyst"]
    pumps = ok(gql(client, t, LIST, {"f": {"category": "PUMP"}, "n": 100}))["products"]
    assert pumps["items"] and all(i["category"] == "PUMP" for i in pumps["items"])
    found = ok(gql(client, t, LIST, {"f": {"search": "pompe"}, "n": 100}))["products"]["items"]
    assert found and all("ompe" in i["name"] for i in found)
    asc = [i["priceCents"] for i in ok(gql(client, t, LIST, {"s": "PRICE_ASC", "n": 100}))["products"]["items"]]
    assert asc == sorted(asc)
    ranged = ok(gql(client, t, LIST, {"f": {"minPriceCents": 5000, "maxPriceCents": 9000}, "n": 100}))["products"]["items"]
    assert ranged and all(5000 <= i["priceCents"] <= 9000 for i in ranged)
    p1 = ok(gql(client, t, LIST, {"p": 1, "n": 5, "s": "PRICE_ASC"}))["products"]
    p2 = ok(gql(client, t, LIST, {"p": 2, "n": 5, "s": "PRICE_ASC"}))["products"]
    assert len(p1["items"]) == len(p2["items"]) == 5 and not ({i["productId"] for i in p1["items"]} & {i["productId"] for i in p2["items"]})


def test_page_size_is_bounded(client, tokens):
    for v in ({"n": 101}, {"p": 0}, {"n": 0}):
        assert err(gql(client, tokens["analyst"], LIST, v))["extensions"]["code"] == "VALIDATION_ERROR"


def test_query_complexity_is_limited(tokens):
    with TestClient(create_app(settings(max_query_depth=2))) as small:
        deep = "{ products { items { compatibility { equipmentModel } } } }"
        r = gql(small, tokens["analyst"], deep)
        assert r.json().get("errors"), "profondeur excessive refusée"
    with TestClient(create_app(settings())) as c:
        aliases = "{ " + " ".join(f"a{i}: product(productId: 1001) {{ productId }}" for i in range(30)) + " }"
        assert gql(c, tokens["analyst"], aliases).json().get("errors"), "trop d'alias refusé"


# ---------------------------------------------------------------------------------------------------------------
# Écriture : product_id, validation, concurrence optimiste, cycle de vie
# ---------------------------------------------------------------------------------------------------------------
def test_concurrent_creations_get_unique_increasing_product_ids(client, tokens):
    with ThreadPoolExecutor(8) as pool:
        results = list(pool.map(lambda _: create(client, tokens["catalog_manager"]), range(16)))
    ids = [ok(r)["createProduct"]["productId"] for r in results]
    assert len(set(ids)) == 16 and min(ids) > 1030
    c = mongo_client("catalog_owner")
    try:
        assert c["reloop_catalog"].counters.find_one({"_id": "product_id"})["seq"] >= max(ids)
    finally:
        c.close()


def test_duplicate_sku_is_a_conflict(client, tokens):
    s = sku()
    ok(create(client, tokens["admin"], sku=s))
    assert err(create(client, tokens["admin"], sku=s))["extensions"]["code"] == "CONFLICT"


@pytest.mark.parametrize("label,over", [
    ("prix négatif", {"priceCents": -1}),
    ("pompe sans tension", {"attributes": {"flow_rate": 1, "pressure": 1, "dimensions": {}}}),
    ("catégorie capteur avec attributs de pompe", {"category": "SENSOR"}),
    ("sku invalide", {"sku": "mauvais sku"}),
    ("nom vide", {"name": "   "}),
])
def test_invalid_input_is_a_validation_error(client, tokens, label, over):
    e = err(create(client, tokens["admin"], **over))
    assert e["extensions"]["code"] == "VALIDATION_ERROR", label


def test_optimistic_concurrency_update_and_publish_flow(client, tokens):
    t = tokens["catalog_manager"]
    p = ok(create(client, t))["createProduct"]
    upd = "mutation($id:Int!,$i:UpdateProductInput!){ updateProduct(productId:$id,input:$i){ version priceCents lifecycle } }"
    r = ok(gql(client, t, upd, {"id": p["productId"], "i": {"expectedVersion": 1, "priceCents": 5500, "publish": True}}))["updateProduct"]
    assert r == {"version": 2, "priceCents": 5500, "lifecycle": "PUBLISHED"}
    stale = err(gql(client, t, upd, {"id": p["productId"], "i": {"expectedVersion": 1, "priceCents": 1}}))
    assert stale["extensions"]["code"] == "CONFLICT"
    seen = ok(gql(client, tokens["customer"], "query($i:Int!){ product(productId:$i){ productId } }", {"i": p["productId"]}))["product"]
    assert seen["productId"] == p["productId"], "publié et actif : visible du client"


def test_archive_hides_from_customer_is_idempotent_and_keeps_history(client, tokens):
    t = tokens["admin"]
    p = ok(create(client, t, publish=True))["createProduct"]
    arch = "mutation($id:Int!,$v:Int!){ archiveProduct(productId:$id, expectedVersion:$v){ status version archivedAt } }"
    a = ok(gql(client, t, arch, {"id": p["productId"], "v": 1}))["archiveProduct"]
    assert a["status"] == "INACTIVE" and a["version"] == 2 and a["archivedAt"]
    assert ok(gql(client, t, arch, {"id": p["productId"], "v": 1}))["archiveProduct"]["version"] == 2, "idempotent"
    q = "query($i:Int!){ product(productId:$i){ productId } }"
    assert ok(gql(client, tokens["customer"], q, {"i": p["productId"]}))["product"] is None
    assert ok(gql(client, t, q, {"i": p["productId"]}))["product"], "l'équipe interne conserve l'historique"


DELETE = "mutation($id:Int!){ deleteDraftProduct(productId:$id){ productId deleted } }"


def test_published_reference_cannot_be_deleted(client, tokens):
    p = ok(create(client, tokens["admin"], publish=True))["createProduct"]
    assert err(gql(client, tokens["admin"], DELETE, {"id": p["productId"]}))["extensions"]["code"] == "NOT_DELETABLE"


def test_draft_deletion_is_refused_when_orders_check_is_unavailable(client, tokens):
    """Sans orders-service configuré, la vérification « déjà commandée » est impossible : refus (échec fermé)."""
    p = ok(create(client, tokens["admin"]))["createProduct"]
    e = err(gql(client, tokens["admin"], DELETE, {"id": p["productId"]}))
    assert e["extensions"]["code"] == "NOT_DELETABLE" and "impossible" in e["message"]


@pytest.mark.parametrize("checker,expected", [(FakeChecker(ordered=False), "deleted"), (FakeChecker(ordered=True), "NOT_DELETABLE"),
                                              (FakeChecker(boom=True), "NOT_DELETABLE")])
def test_draft_deletion_with_orders_check(tokens, checker, expected):
    with TestClient(create_app(settings(), checker=checker)) as c:
        p = ok(create(c, tokens["admin"]))["createProduct"]
        r = gql(c, tokens["admin"], DELETE, {"id": p["productId"]})
        if expected == "deleted":
            assert ok(r)["deleteDraftProduct"]["deleted"] is True
            assert ok(gql(c, tokens["admin"], "query($i:Int!){ product(productId:$i){ productId } }", {"i": p["productId"]}))["product"] is None
        else:
            assert err(r)["extensions"]["code"] == expected


def test_unknown_product_is_not_found_on_write(client, tokens):
    e = err(gql(client, tokens["admin"], "mutation{ archiveProduct(productId: 999999999, expectedVersion: 1){ productId } }"))
    assert e["extensions"]["code"] == "NOT_FOUND"


# ---------------------------------------------------------------------------------------------------------------
# Compte technique, corrélation, santé
# ---------------------------------------------------------------------------------------------------------------
def test_service_account_can_read_but_not_write(client, tokens):
    assert ok(gql(client, tokens["service_account"], "{ products(pageSize:1){ total } }"))["products"]["total"] > 0
    assert err(create(client, tokens["service_account"]))["extensions"]["code"] == "FORBIDDEN"


def test_correlation_id_is_echoed_and_present_in_errors(client, tokens):
    r = gql(client, tokens["analyst"], "mutation{ archiveProduct(productId:1001, expectedVersion:1){ productId } }", headers={"X-Correlation-Id": "corr-123"})
    assert r.headers["x-correlation-id"] == "corr-123" and err(r)["extensions"]["correlation_id"] == "corr-123"


def test_health_endpoints_need_no_token(client):
    assert client.get("/health/live").json() == {"status": "UP"}
    r = client.get("/health/ready")
    assert r.status_code == 200 and r.json()["dependencies"]["mongodb"] == "UP"

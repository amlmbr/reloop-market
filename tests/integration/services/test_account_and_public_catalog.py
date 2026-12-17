"""Catalogue publié sans connexion (ADR-041) et « mon compte » (fiche et préférences), sur la pile réelle, par la passerelle."""
import secrets
import sys
import uuid
from pathlib import Path

import httpx
import pytest
from conftest import ORDERS, pg_connect

from test_catalog_descriptors import make
from test_nginx_gateway import GATEWAY, gw
from test_orders_service import make_product, order  # noqa: F401  (fixture réutilisée)
from test_recette_via_nginx import gql

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "auth"))
import kc  # noqa: E402

PUBLIC = f"{GATEWAY}/v1/catalog/public"
INTERNAL = {"version", "status", "lifecycle", "images_curated", "library_id", "_id", "createdAt", "updatedAt", "availability", "tags"}


def test_a_visitor_reads_published_products_and_nothing_else(tokens):
    published = make(tokens, name="Pièce publique visible")
    draft = make(tokens, publish=False)
    r = httpx.get(f"{PUBLIC}/products", params={"search": published["sku"]}, timeout=30)
    assert r.status_code == 200 and [i["sku"] for i in r.json()["items"]] == [published["sku"]]
    item = r.json()["items"][0]
    assert not INTERNAL & set(item), sorted(INTERNAL & set(item))
    assert httpx.get(f"{PUBLIC}/products/{published['productId']}", timeout=30).json()["sku"] == published["sku"]
    assert httpx.get(f"{PUBLIC}/products/{draft['productId']}", timeout=30).status_code == 404, "un brouillon n'existe pas pour un visiteur"
    assert httpx.get(f"{PUBLIC}/products", params={"search": draft["sku"]}, timeout=30).json()["total"] == 0
    assert httpx.get(f"{PUBLIC}/products", params={"page_size": 25}, timeout=30).status_code == 422
    refs = httpx.get(f"{PUBLIC}/referentials", timeout=30).json()
    assert {"AUTOMOTIVE", "AERONAUTICS"} <= {s["code"] for s in refs["sectors"]}


def test_the_public_routes_accept_no_write_and_open_nothing_else():
    assert httpx.post(f"{PUBLIC}/products", json={}, timeout=30).status_code == 405
    assert httpx.delete(f"{PUBLIC}/products/1001", timeout=30).status_code == 405
    for path in ("/v1/catalog/referentials", "/v1/catalog/library", "/v1/customers/me", "/v1/orders"):
        assert httpx.get(f"{GATEWAY}{path}", timeout=30).status_code == 401, path
    assert httpx.post(f"{GATEWAY}/v1/catalog/graphql", json={"query": "{__typename}"}, timeout=30).status_code == 401


@pytest.fixture()
def newcomer():
    """Un compte de connexion neuf, sans fiche client (comme après une inscription). Mot de passe aléatoire, jamais écrit ; compte retiré à la fin."""
    admin = kc.Admin()
    name, password = f"tst-account-{uuid.uuid4().hex[:10]}", secrets.token_urlsafe(18)
    base = f"{kc.BASE}/admin/realms/reloop/users"
    r = httpx.post(base, headers=admin.h, timeout=20, json={"username": name, "enabled": True, "emailVerified": True, "email": f"{name}@reloop.example", "firstName": "Essai", "lastName": "Compte",
                                                            "credentials": [{"type": "password", "value": password, "temporary": False}]})
    assert r.status_code == 201, r.status_code
    user_id = r.headers["location"].rsplit("/", 1)[-1]
    try:
        yield name, kc.login("reloop-customer-web", name, password).access_token
    finally:
        httpx.delete(f"{base}/{user_id}", headers=kc.Admin().h, timeout=20)
        with pg_connect("orders_owner") as c:
            c.execute("DELETE FROM user_preferences WHERE auth_subject = %s", (user_id,))
            c.commit()


def test_a_new_account_creates_its_own_record_then_edits_only_its_contact_details(tokens, newcomer):
    name, token = newcomer
    assert gw(token, "GET", "/v1/customers/me").status_code == 404
    assert gw(token, "PUT", "/v1/customers/me", json={"city": "Lyon"}).status_code == 422, "nom et e-mail requis à la création"
    created = gw(token, "PUT", "/v1/customers/me", json={"name": "Essai Compte", "email": f"{name}@reloop.example", "city": "Lyon", "country_code": "fr"})
    assert created.status_code == 200, created.text
    body = created.json()
    assert body["customer_type"] == "INDIVIDUAL" and body["city"] == "Lyon" and body["country_code"] == "FR" and body["linked_account"]
    updated = gw(token, "PUT", "/v1/customers/me", json={"city": "Paris", "phone": "0100000000"}).json()
    assert updated["id"] == body["id"] and updated["city"] == "Paris" and updated["email"] == body["email"]
    untouched = gw(token, "PUT", "/v1/customers/me", json={})
    assert untouched.status_code == 200, untouched.text
    assert (untouched.json()["city"], untouched.json()["phone"]) == ("Paris", "0100000000"), "un corps vide n'efface rien"
    cleared = gw(token, "PUT", "/v1/customers/me", json={"phone": ""}).json()
    assert cleared["phone"] is None and cleared["city"] == "Paris", "seul le champ envoyé vide est effacé"
    for forbidden in ({"email": "autre@reloop.example"}, {"name": "Autre entreprise"}):
        assert gw(token, "PUT", "/v1/customers/me", json=forbidden).status_code == 422, forbidden
    again = gw(token, "GET", "/v1/customers/me").json()
    assert again["city"] == "Paris" and again["company_name"] == "Essai Compte"
    assert gw(tokens["customer"], "GET", "/v1/customers/me").json()["id"] != body["id"], "chacun ne lit que sa fiche"


def test_preferences_belong_to_the_account_and_the_latest_choice_wins(tokens, newcomer):
    _, token = newcomer
    assert gw(token, "GET", "/v1/customers/me/preferences").json() == {"language": None, "theme": None, "updated_at": None}
    saved = gw(token, "PUT", "/v1/customers/me/preferences", json={"language": "en", "theme": "dark"}).json()
    assert (saved["language"], saved["theme"]) == ("en", "dark")
    older = gw(token, "PUT", "/v1/customers/me/preferences", json={"language": "fr", "chosen_at": "2020-01-01T00:00:00Z"}).json()
    assert older["language"] == "en", "un choix plus ancien ne remplace pas le plus récent"
    assert gw(token, "PUT", "/v1/customers/me/preferences", json={"language": "de"}).status_code == 422
    assert gw(tokens["customer"], "GET", "/v1/customers/me/preferences").json()["language"] != "de"


def test_a_visitor_never_reaches_an_archived_reference_nor_personal_or_internal_routes(tokens):
    archived = gql(tokens["customer"], "query($q:String!){ products(filter:{search:$q}){ total } }", {"q": "RL-ACC-0003"}).json()["data"]["products"]["total"]
    assert archived == 0, "référence inactive du jeu de démonstration"
    assert httpx.get(f"{PUBLIC}/products", params={"search": "RL-ACC-0003"}, timeout=30).json()["total"] == 0
    assert httpx.get(f"{PUBLIC}/products/1028", timeout=30).status_code == 404
    for path in ("/v1/customers", "/v1/customers/1", "/v1/customers/me/preferences", "/v1/deliveries", "/v1/inventory", "/v1/availability?product_ids=1001", "/v1/repairs", "/v1/dashboard/kpis"):
        assert httpx.get(f"{GATEWAY}{path}", timeout=30).status_code == 401, path


def test_a_new_account_orders_for_itself_and_cannot_choose_its_business_identity(tokens, newcomer, make_product):
    name, token = newcomer
    pid = make_product(stock=3)
    assert order(token, [(pid, 1)]).status_code == 403, "sans fiche client, aucune commande"
    theirs = gw(tokens["customer"], "GET", "/v1/customers/me").json()
    stolen = gw(token, "PUT", "/v1/customers/me", json={"name": "Essai", "email": theirs["email"]})
    assert stolen.status_code == 409, "l'e-mail d'une fiche existante ne permet pas de la reprendre"
    assert gw(token, "GET", "/v1/customers/me").status_code == 404
    mine = gw(token, "PUT", "/v1/customers/me", json={"name": "Essai Compte", "email": f"{name}@reloop.example", "id": theirs["id"], "customer_id": theirs["id"],
                                                      "customer_type": "PROFESSIONAL", "roles": ["admin"], "auth_subject": "autre"})
    assert mine.status_code in (200, 422), mine.text                      # champs en trop : ignorés ou refusés, jamais appliqués
    if mine.status_code == 422:
        mine = gw(token, "PUT", "/v1/customers/me", json={"name": "Essai Compte", "email": f"{name}@reloop.example"})
    me = mine.json()
    assert me["id"] != theirs["id"] and me["customer_type"] == "INDIVIDUAL"
    for attempt in ({"customer_id": theirs["id"]},):
        r = httpx.post(f"{ORDERS}/v1/orders", json={**attempt, "items": [{"product_id": pid, "quantity": 1}]}, headers={"Authorization": f"Bearer {token}", "Idempotency-Key": uuid.uuid4().hex}, timeout=30)
        assert r.status_code == 403, "commander pour un autre client est refusé"
    placed = order(token, [(pid, 1)])
    assert placed.status_code in (200, 201), placed.text
    assert placed.json()["customer_id"] == me["id"]
    assert gw(tokens["customer"], "GET", f"/v1/orders/{placed.json()['id']}").status_code in (403, 404), "un autre client ne la lit pas"
    for method, path in (("GET", f"/v1/customers/{theirs['id']}"), ("GET", "/v1/customers")):
        assert gw(token, method, path).status_code == 403, path
    assert gw(token, "PUT", f"/v1/customers/{theirs['id']}", json={"city": "x"}).status_code in (403, 404, 405)


@pytest.mark.parametrize("role,method,path,body", [
    ("catalog_manager", "GET", "/v1/orders", None), ("catalog_manager", "GET", "/v1/customers", None), ("catalog_manager", "GET", "/v1/deliveries", None),
    ("catalog_manager", "GET", "/v1/customers/me", None), ("analyst", "PUT", "/v1/customers/me", {"city": "x"}), ("analyst", "POST", "/v1/catalog/referentials/sector", {"code": "x1", "label": "x"}),
    ("courier", "GET", "/v1/orders", None), ("courier", "GET", "/v1/customers", None), ("courier", "GET", "/v1/inventory", None), ("courier", "GET", "/v1/catalog/library", None),
    ("customer", "GET", "/v1/customers", None), ("customer", "GET", "/v1/deliveries", None), ("customer", "DELETE", "/v1/catalog/library/RL-PH-05", None),
])
def test_each_role_is_refused_outside_its_scope_even_by_direct_access(tokens, role, method, path, body):
    token = tokens[role]
    status = gw(token, method, path, **({"json": body} if body is not None else {})).status_code
    assert status == 403, f"{role} {method} {path} -> {status}"

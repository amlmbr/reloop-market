"""Recette métier à travers l'API gateway NGINX : catalogue (GraphQL), traçabilité des exemplaires, commandes / paiement / Saga.
Tous les appels sont PUBLICS (port 18081) ; la destination effective de chaque famille d'appels est relue dans le journal d'accès de NGINX.
Les effets sont recoupés dans les domaines propriétaires (stock, paiements) par les API et, pour les verrous, par la base. Données `RL-TST-NGX-*`.
Limite : la simulation de paiement (`X-Simulate-Payment`) est retirée par la gateway par conception ; le refus est provoqué par le montant
(au-delà du plafond simulé), le résultat « inconnu » et le délai de paiement ne sont testables qu'en appel direct (tests/integration/services)."""
import json
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest

from conftest import auth
from test_nginx_gateway import GATEWAY, gw, log_of
from test_orders_service import compose, make_product, wait_healthy  # noqa: F401
from run_guard import new_sku  # noqa: E402  (SKU marqué par l'identité de l'exécution : voir tests/run_guard.py)

PUMP = {"voltage": 230, "flow_rate": 150, "pressure": 15, "dimensions": {"length_mm": 100}}
CREATE = "mutation($i: CreateProductInput!){ createProduct(input:$i){ productId version sku priceCents status } }"


def gql(tok, query, variables=None, corr=None):
    h = {"X-Correlation-Id": corr} if corr else {}
    return gw(tok, "POST", "/v1/catalog/graphql", json={"query": query, "variables": variables or {}}, headers=h)


def new_product(tokens, price=5000, publish=True, attrs=None, name="Pompe recette NGINX"):
    sku = new_sku("NGX")
    r = gql(tokens["catalog_manager"], CREATE, {"i": {"sku": sku, "name": name, "category": "PUMP", "priceCents": price, "attributes": attrs or PUMP, "publish": publish}})
    d = r.json()
    assert r.status_code == 200 and "errors" not in d, d
    return d["data"]["createProduct"]


def stock_line(tokens, pid, wh=3):
    items = gw(tokens["admin"], "GET", "/v1/inventory", params={"product_id": pid, "warehouse_id": wh}).json()["items"]
    return items[0] if items else None


def add_stock(tokens, pid, qty):
    r = gw(tokens["service_account"], "POST", "/v1/inventory", json={"product_id": pid, "warehouse_id": 3, "quantity": qty}, headers={"Idempotency-Key": "ngx-" + uuid.uuid4().hex})
    assert r.status_code == 201, r.text


def place(tok, items, key=None):
    return gw(tok, "POST", "/v1/orders", json={"items": [{"product_id": p, "quantity": n} for p, n in items]}, headers={"Idempotency-Key": key or "ngx-" + uuid.uuid4().hex})


# ---- 6.2 catalogue et référence ---------------------------------------------------------------------------------------------------------
def test_catalogue_reference_created_modified_found_and_archived_through_nginx(tokens):
    corr = "cat-" + uuid.uuid4().hex[:8]
    token = "zz" + uuid.uuid4().hex[:10]   # mot unique : la recherche plein texte le retrouve sans bruit des autres références
    p = new_product(tokens, price=12345, name=f"Pompe {token}")
    assert p["priceCents"] == 12345 and isinstance(p["priceCents"], int), "centimes entiers"
    r = gql(tokens["catalog_manager"], "mutation($id: Int!, $i: UpdateProductInput!){ updateProduct(productId:$id, input:$i){ version priceCents name attributes } }",
            {"id": p["productId"], "i": {"name": f"Pompe {token} modifiée", "priceCents": 13999, "attributes": {**PUMP, "flow_rate": 175, "colour": "gris"}, "expectedVersion": p["version"]}}, corr=corr)
    d = r.json()
    assert "errors" not in d, d
    up = d["data"]["updateProduct"]
    assert up["priceCents"] == 13999 and up["version"] == p["version"] + 1 and up["attributes"]["flow_rate"] == 175 and up["attributes"]["colour"] == "gris", "attribut variable conservé"
    entry = log_of(corr)
    assert entry["route"] == "catalog" and entry["upstream"].endswith(":8004") and "catalog_manager" in entry["roles"]
    # concurrence optimiste : une version périmée est refusée
    stale = gql(tokens["catalog_manager"], "mutation($id: Int!, $i: UpdateProductInput!){ updateProduct(productId:$id, input:$i){ version } }",
                {"id": p["productId"], "i": {"name": "x", "expectedVersion": p["version"]}}).json()
    assert stale["errors"][0]["extensions"]["code"] == "CONFLICT"
    # recherche par le moteur Strawberry via le chemin public
    found = gql(tokens["customer"], "query($q: String!){ products(filter:{search:$q}, pageSize: 20){ total items { productId sku priceCents } } }", {"q": token}).json()
    assert any(i["productId"] == p["productId"] for i in found["data"]["products"]["items"])
    # un SKU en double est refusé (index unique)
    dup = gql(tokens["catalog_manager"], CREATE, {"i": {"sku": p["sku"], "name": "double", "category": "PUMP", "priceCents": 1, "attributes": PUMP}}).json()
    assert dup["errors"][0]["extensions"]["code"] in ("CONFLICT", "DUPLICATE_SKU", "VALIDATION_ERROR"), dup["errors"]
    # attribut obligatoire manquant -> validation
    bad = gql(tokens["catalog_manager"], CREATE, {"i": {"sku": new_sku("NGX"), "name": "x", "category": "PUMP", "priceCents": 10, "attributes": {"voltage": 230}}}).json()
    assert bad["errors"][0]["extensions"]["code"] == "VALIDATION_ERROR"
    # disponibilité remontée par le stock (service propriétaire), pas par le catalogue
    add_stock(tokens, p["productId"], 4)
    av = gw(tokens["customer"], "GET", "/v1/availability", params={"product_ids": p["productId"]}).json()
    assert av[0]["quantity_available"] == 4 and av[0]["status"] == "LOW", av  # 4 pièces : sous le seuil de réapprovisionnement -> LOW (règle du service Stock)
    # produit commandé : l'archivage conserve la référence, la suppression physique est refusée
    o = place(tokens["customer"], [(p["productId"], 1)]).json()
    assert o["status"] == "PAID"
    cur = gql(tokens["customer"], "{ product(productId: %d){ version } }" % p["productId"]).json()["data"]["product"]["version"]
    arch = gql(tokens["catalog_manager"], "mutation($id:Int!,$v:Int!){ archiveProduct(productId:$id, expectedVersion:$v){ status } }", {"id": p["productId"], "v": cur}).json()
    assert arch["data"]["archiveProduct"]["status"].lower() == "inactive"
    assert gql(tokens["catalog_manager"], "mutation($id:Int!){ deleteDraftProduct(productId:$id){ deleted } }", {"id": p["productId"]}).json()["errors"][0]["extensions"]["code"] in ("NOT_DELETABLE", "CONFLICT")
    again = place(tokens["customer"], [(p["productId"], 1)])
    assert again.status_code in (201, 400, 409, 422) and (again.status_code != 201 or again.json()["status"] != "PAID"), "produit archivé : plus commandable"


def test_graphql_rights_are_evaluated_in_the_resolvers_behind_nginx(tokens):
    """Alias, requêtes multiples et mutations : la gateway ne voit que « POST /v1/catalog/graphql » ; les droits restent dans les résolveurs."""
    p = new_product(tokens)
    arch = "mutation { a: archiveProduct(productId: %d, expectedVersion: 1){ productId } b: archiveProduct(productId: %d, expectedVersion: 1){ productId } }" % (p["productId"], p["productId"])
    for role in ("customer", "analyst", "sales", "logistics"):
        d = gql(tokens[role], arch).json()
        codes = [e["extensions"]["code"] for e in d["errors"]]
        assert codes and set(codes) == {"FORBIDDEN"}, (role, d)
    d = gql(tokens["customer"], CREATE, {"i": {"sku": "RL-TST-NGX-FORB0001", "name": "x", "category": "PUMP", "priceCents": 1, "attributes": PUMP}}).json()
    assert d["errors"][0]["extensions"]["code"] == "FORBIDDEN"
    assert gql(None, "{ products(pageSize: 1){ total } }").status_code == 401, "GraphQL sans jeton : refusé par la gateway avant le résolveur"
    # lecture : autorisée à un client
    assert gql(tokens["customer"], "{ products(pageSize: 1){ total } }").json()["data"]["products"]["total"] >= 1


# ---- 6.3 traçabilité des exemplaires --------------------------------------------------------------------------------------------------------
def receive(tokens, pid, serial=None):
    r = gw(tokens["logistics"], "POST", "/v1/inventory/units", json={"product_id": pid, "warehouse_id": 3, "serial_number": serial or "SN-NGX-" + uuid.uuid4().hex[:8].upper(), "origin": "recette NGINX : déposé par un client"})
    assert r.status_code == 201, r.text
    return r.json()


def qc(tokens, uid, result, grade="B"):
    body = {"check_type": "FUNCTIONAL", "result": result, **({"grade": grade} if result == "PASS" else {})}
    return gw(tokens["logistics"], "POST", f"/v1/inventory/units/{uid}/quality-checks", json=body)


def test_unit_traceability_through_nginx(tokens):
    pid = new_product(tokens)["productId"]
    u = receive(tokens, pid)
    assert u["status"] == "PENDING_QC" and u["product_id"] == pid and u["warehouse_id"] == 3 and u["serial_number"].startswith("SN-NGX-") and "recette NGINX" in (u.get("origin") or "")
    assert stock_line(tokens, pid) is None, "en attente de contrôle : indisponible"
    assert gw(tokens["service_account"], "POST", f"/v1/inventory/units/{u['id']}/reserve", json={"repair_id": str(uuid.uuid4())}, headers={"Idempotency-Key": "ngx-" + uuid.uuid4().hex}).status_code == 409, "non contrôlé : ni proposé ni réservable"
    # contrôle refusé : bloque la réservation
    bad = receive(tokens, pid)
    assert qc(tokens, bad["id"], "FAIL").json()["status"] == "REJECTED"
    assert gw(tokens["service_account"], "POST", f"/v1/inventory/units/{bad['id']}/reserve", json={"repair_id": str(uuid.uuid4())}, headers={"Idempotency-Key": "ngx-" + uuid.uuid4().hex}).status_code == 409
    # contrôle validé : disponible
    ok = qc(tokens, u["id"], "PASS", "B").json()
    assert ok["status"] == "IN_STOCK" and ok["grade"] == "B" and stock_line(tokens, pid)["quantity_available"] == 1
    repair = str(uuid.uuid4())
    res = gw(tokens["service_account"], "POST", f"/v1/inventory/units/{u['id']}/reserve", json={"repair_id": repair}, headers={"Idempotency-Key": "ngx-" + uuid.uuid4().hex})
    assert res.status_code in (200, 201) and res.json()["status"] == "RESERVED" and res.json()["reservation_id"]
    assert stock_line(tokens, pid)["quantity_available"] == 0
    rel = gw(tokens["service_account"], "POST", f"/v1/inventory/units/{u['id']}/release", json={"reason": "recette"}).json()
    assert rel["status"] == "IN_STOCK" and stock_line(tokens, pid)["quantity_available"] == 1
    hist = [h["event_type"] for h in gw(tokens["service_account"], "GET", f"/v1/inventory/units/{u['id']}").json()["history"]]
    assert hist == ["RECEIVED", "QUALITY_CHECK", "RESERVED", "RELEASED"], hist
    # droits : un client ne voit pas les exemplaires ; les rôles non logistiques ne réceptionnent pas
    assert gw(tokens["customer"], "GET", f"/v1/inventory/units/{u['id']}").status_code == 403
    assert gw(tokens["customer"], "POST", "/v1/inventory/units", json={"product_id": pid, "warehouse_id": 3, "serial_number": "SN-NGX-X"}).status_code == 403
    # le lien commande <-> exemplaire n'existe pas encore côté commande (limite documentée) : la réservation d'exemplaire ne porte qu'un repair_id
    assert "order_id" not in json.dumps(res.json()) or res.json().get("order_id") is None


# ---- 6.4 commandes, paiement, Saga -----------------------------------------------------------------------------------------------------------
def test_order_paid_declined_insufficient_replayed_and_concurrent_through_nginx(tokens):
    # stock disponible + paiement accepté
    p = new_product(tokens, price=5000)["productId"]
    add_stock(tokens, p, 6)
    corr = "ord-" + uuid.uuid4().hex[:8]
    key = "ngx-" + uuid.uuid4().hex
    body = {"items": [{"product_id": p, "quantity": 2}]}
    a = gw(tokens["customer"], "POST", "/v1/orders", json=body, headers={"Idempotency-Key": key, "X-Correlation-Id": corr})
    assert a.status_code == 201 and a.json()["status"] == "PAID" and a.json()["total_cents"] == 10000
    entry = log_of(corr)
    assert entry["route"] == "orders" and entry["upstream"].endswith(":8001") and entry["status"] == 201
    s = stock_line(tokens, p)
    assert (s["quantity_on_hand"], s["quantity_reserved"], s["quantity_available"]) == (6, 2, 4), "réservation confirmée"
    # double clic / rejeu : même commande, aucune seconde réservation
    b = gw(tokens["customer"], "POST", "/v1/orders", json=body, headers={"Idempotency-Key": key})
    assert b.status_code == 200 and b.json()["id"] == a.json()["id"] and stock_line(tokens, p)["quantity_reserved"] == 2
    assert gw(tokens["customer"], "POST", "/v1/orders", json={"items": [{"product_id": p, "quantity": 3}]}, headers={"Idempotency-Key": key}).status_code == 409, "même clé, autre corps"
    # paiement refusé (montant au-delà du plafond simulé) : réservation libérée
    big = new_product(tokens, price=2_100_000)["productId"]
    add_stock(tokens, big, 2)
    d = place(tokens["customer"], [(big, 1)]).json()
    assert d["status"] == "PAYMENT_FAILED"
    sl = stock_line(tokens, big)
    assert (sl["quantity_reserved"], sl["quantity_available"]) == (0, 2), "stock rendu après la compensation"
    detail = gw(tokens["customer"], "GET", f"/v1/orders/{d['id']}").json()
    assert detail["saga"]["state"] == "COMPENSATED" and "STOCK_RELEASED" in detail["saga"]["steps"]
    # stock insuffisant
    c = place(tokens["customer"], [(p, 50)]).json()
    assert c["status"] == "CANCELLED" and gw(tokens["customer"], "GET", f"/v1/orders/{c['id']}").json()["saga"]["state"] == "FAILED"
    # concurrence : 3 pièces, 8 demandes simultanées d'une pièce -> exactement 3 commandes payées
    q = new_product(tokens)["productId"]
    add_stock(tokens, q, 3)
    toks = ["customer", "customer_b"] * 4
    with ThreadPoolExecutor(8) as pool:
        results = list(pool.map(lambda t: place(tokens[t], [(q, 1)]).json(), toks))
    statuses = sorted(r["status"] for r in results)
    assert statuses.count("PAID") == 3 and statuses.count("CANCELLED") == 5, statuses
    sq = stock_line(tokens, q)
    assert (sq["quantity_on_hand"], sq["quantity_reserved"], sq["quantity_available"]) == (3, 3, 0), "aucun survente"
    # isolation : un autre client ne lit pas la commande
    assert gw(tokens["customer_b"], "GET", f"/v1/orders/{a.json()['id']}").status_code == 404


def test_inventory_outage_gives_a_controlled_answer_through_nginx_then_recovers(tokens):
    p = new_product(tokens)["productId"]
    add_stock(tokens, p, 2)
    try:
        assert compose("stop", "stock-service").returncode == 0
        t0 = time.time()
        r = place(tokens["customer"], [(p, 1)])
        assert r.status_code in (201, 202, 409, 502, 503, 504) and time.time() - t0 < 30, (r.status_code, r.text[:160])
        if r.status_code == 201:
            assert r.json()["status"] in ("CANCELLED", "STOCK_UNAVAILABLE", "PENDING", "FAILED"), "jamais PAID sans réservation de stock"
        assert "Exception" not in r.text
        assert gw(tokens["analyst"], "GET", "/v1/orders", params={"page_size": 1}).status_code == 200, "les autres routes restent disponibles"
    finally:
        compose("start", "stock-service")
        wait_healthy("stock-service", 8002)
    ok = place(tokens["customer"], [(p, 1)])
    assert ok.status_code == 201, ok.text
    # disjoncteur éventuellement encore ouvert : la commande reste en cours (PENDING) puis la Saga la mène à PAID sans intervention
    deadline, status = time.time() + 120, ok.json()["status"]
    while status != "PAID" and time.time() < deadline:
        time.sleep(3)
        status = gw(tokens["customer"], "GET", f"/v1/orders/{ok.json()['id']}").json()["status"]
    assert status == "PAID", f"la Saga n'a pas repris après le redémarrage de Stock : {status}"
    s = stock_line(tokens, p)
    assert s["quantity_reserved"] >= 1 and s["quantity_on_hand"] == 2, s

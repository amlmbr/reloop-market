"""Remises « acheté avec » de bout en bout sur la pile réelle : publication réservée à l'administration, devis, commande facturée au prix
remisé (paiement compris), remise après achat une seule fois, et cohérence avec les recommandations du modèle.
Les offres publiées avant ces tests sont remises en place à la fin."""
import uuid

import httpx
import pytest

from conftest import CATALOG, INVENTORY, ORDERS, PAYMENT, auth, q
from common import pg_connect
from run_guard import new_sku
from test_orders_service import get_order, make_product, order  # noqa: F401  (make_product est une fixture)

GATEWAY = "http://127.0.0.1:18081"


@pytest.fixture(autouse=True)
def keep_published_offers():
    with pg_connect("orders_owner") as c:
        before = q(c, "SELECT trigger_product_id, offered_product_id, discount_percent, score, model_version, published_by, published_at "
                      "FROM cross_sell_offers WHERE active")
    yield
    with pg_connect("orders_owner") as c:
        q(c, "UPDATE cross_sell_offers SET active = FALSE WHERE active")
        for row in before:
            q(c, "UPDATE cross_sell_offers SET discount_percent = %s, score = %s, model_version = %s, published_by = %s, published_at = %s, active = TRUE "
                 "WHERE trigger_product_id = %s AND offered_product_id = %s", (*row[2:], row[0], row[1]))
        c.commit()


def publish(tok, pairs):
    items = [{"trigger_product_id": a, "offered_product_id": b, "discount_percent": d, "score": 1.0} for a, b, d in pairs]
    return httpx.put(f"{ORDERS}/v1/offers", json={"model_version": "test", "items": items}, headers=auth(tok), timeout=20)


def quote(tok, *lines, base=ORDERS):
    return httpx.get(f"{base}/v1/offers/quote", params=[("items", f"{p}:{n}") for p, n in lines], headers=auth(tok), timeout=30)


def discounts(response):
    assert response.status_code == 200, response.text
    return {line["product_id"]: line["discount_percent"] for line in response.json()["lines"]}


def test_only_an_admin_publishes_and_bad_offers_are_refused(tokens):
    for role in ("sales", "customer", "analyst", "service_account"):
        assert publish(tokens[role], []).status_code == 403, role
    for bad in ([(5, 5, 10)], [(5, 6, 31)], [(5, 6, 0)], [(5, 6, 10), (5, 6, 15)]):
        assert publish(tokens["admin"], bad).status_code == 422, bad
    assert httpx.get(f"{ORDERS}/v1/offers", params={"product_ids": 1}, timeout=20).status_code == 401
    assert quote(tokens["analyst"], (1, 1)).status_code == 403
    assert httpx.get(f"{ORDERS}/v1/offers/quote", params={"items": "abc"}, headers=auth(tokens["customer"]), timeout=20).status_code == 422


def test_the_server_applies_the_discount_to_the_quote_the_order_and_the_payment(tokens, make_product):  # noqa: F811
    main, accessory = make_product(price=10000), make_product(price=999)
    customer = tokens["customer"]
    assert discounts(quote(customer, (main, 1), (accessory, 1))) == {main: 0, accessory: 0}      # rien de publié

    assert publish(tokens["admin"], [(main, accessory, 10)]).json()["published"] == 1
    offers = httpx.get(f"{ORDERS}/v1/offers", params={"product_ids": main}, headers=auth(customer), timeout=20).json()["items"]
    assert [(o["offered_product_id"], o["discount_percent"]) for o in offers] == [(accessory, 10)]
    assert discounts(quote(customer, (accessory, 1))) == {accessory: 0}                          # sans le produit principal : plein tarif
    assert discounts(quote(customer, (main, 1), (accessory, 2))) == {main: 0, accessory: 0}      # plus d'accessoires que de pièces
    preview = quote(customer, (main, 1), (accessory, 1)).json()
    assert preview["total_cents"] == 10899 and preview["discount_cents"] == 100 and preview["list_total_cents"] == 10999

    r = order(customer, [(main, 1), (accessory, 1)])
    assert r.status_code == 201, r.text
    assert r.json()["status"] == "PAID" and r.json()["total_cents"] == 10899
    detail = get_order(customer, r.json()["id"]).json()
    line = next(i for i in detail["items"] if i["product_id"] == accessory)
    assert (line["list_unit_price_cents"], line["unit_price_cents"], line["discount_percent"], line["line_total_cents"]) == (999, 899, 10, 899)
    payments = httpx.get(f"{PAYMENT}/v1/payments", params={"order_id": r.json()["id"]}, headers=auth(tokens["admin"]), timeout=20)
    assert payments.status_code == 200, payments.text
    assert payments.json()["amount_cents"] == 10899                                              # le montant encaissé est le total remisé


def test_a_purchase_gives_the_discount_afterwards_once_and_only_to_the_buyer(tokens, make_product):  # noqa: F811
    main, related = make_product(price=10000), make_product(price=2000)
    customer = tokens["customer"]
    assert publish(tokens["admin"], [(main, related, 20)]).status_code == 200
    assert order(customer, [(main, 1)]).json()["status"] == "PAID"

    assert discounts(quote(customer, (related, 1))) == {related: 20}
    assert discounts(quote(tokens["customer_b"], (related, 1))) == {related: 0}                  # l'achat d'un autre client ne compte pas
    r = order(customer, [(related, 1)])
    assert r.json()["status"] == "PAID" and r.json()["total_cents"] == 1600
    assert discounts(quote(customer, (related, 1))) == {related: 0}                              # une seule fois

    assert publish(tokens["admin"], []).status_code == 200
    assert discounts(quote(customer, (main, 1), (related, 1))) == {main: 0, related: 0}          # offres retirées


def test_recommended_discount_is_the_price_the_server_charges(tokens):
    """Modèle + stock + offres + devis, par la passerelle, sur le catalogue de démonstration (aucune commande : le stock n'est pas touché)."""
    customer = tokens["customer"]
    products = httpx.post(CATALOG, headers=auth(customer), timeout=30, json={
        "query": "{ products(filter:{lifecycle: PUBLISHED, status: ACTIVE}, sort: NAME_ASC, pageSize:100){ items{ productId priceCents } } }",
    }).json()["data"]["products"]["items"]

    def recommend(pid):
        r = httpx.get(f"{GATEWAY}/v1/recommendations/basket", params={"product_ids": pid, "limit": 10}, headers=auth(customer), timeout=60)
        assert r.status_code == 200, r.text
        return r.json()

    for trigger in sorted(products, key=lambda p: -p["priceCents"]):
        body = recommend(trigger["productId"])
        cheaper = [i for i in body["items"] if i["price_cents"] < trigger["priceCents"]]
        if cheaper:
            break
    else:
        pytest.fail("aucune recommandation moins chère dans le catalogue de démonstration")
    assert "SIMULÉS" in body["training_data"] and body["offers_available"] is True
    assert trigger["productId"] not in [i["product_id"] for i in body["items"]]

    picked = cheaper[0]["product_id"]
    assert publish(tokens["admin"], [(trigger["productId"], picked, 15)]).status_code == 200
    item = next(i for i in recommend(trigger["productId"])["items"] if i["product_id"] == picked)
    assert item["discount_percent"] == 15 and item["with_product_id"] == trigger["productId"]
    line = next(x for x in quote(customer, (trigger["productId"], 1), (picked, 1), base=GATEWAY).json()["lines"] if x["product_id"] == picked)
    assert line["unit_price_cents"] == item["discounted_price_cents"]


def test_a_product_added_today_is_recommended_without_retraining(tokens):
    """Un moteur aéronautique ajouté au catalogue, compatible avec un équipement existant : proposé et déclencheur de propositions, marqué « estimé »."""
    manager, customer = tokens["catalog_manager"], tokens["customer"]

    def catalog(token, query, variables=None):
        r = httpx.post(CATALOG, json={"query": query, "variables": variables or {}}, headers=auth(token), timeout=30)
        assert r.status_code == 200 and not r.json().get("errors"), r.text
        return r.json()["data"]

    aero = catalog(customer, "{ products(filter:{lifecycle: PUBLISHED, status: ACTIVE, sector: AERONAUTICS}, sort: NAME_ASC, pageSize:50){ "
                             "items{ productId category compatibility{ equipmentModel } } } }")["products"]["items"]
    host = next(p for p in aero if p["category"] != "MOTOR" and p["compatibility"])
    model = host["compatibility"][0]["equipmentModel"]
    new = catalog(manager, "mutation($i: CreateProductInput!){ createProduct(input:$i){ productId } }", {"i": {
        "sku": new_sku("T"), "name": "Moteur d'essai aéronautique", "category": "MOTOR", "sector": "AERONAUTICS", "priceCents": 90000, "publish": True,
        "attributes": {"voltage": 24, "power_w": 400, "rotation_speed_rpm": 3000},
        "compatibility": [{"equipmentModel": model, "validated": False}]}})["createProduct"]["productId"]
    r = httpx.post(f"{INVENTORY}/v1/inventory", json={"product_id": new, "warehouse_id": 3, "quantity": 5},
                   headers={**auth(tokens["service_account"]), "Idempotency-Key": "offres-" + uuid.uuid4().hex}, timeout=30)
    assert r.status_code == 201, r.text

    def recommend(pid):
        r = httpx.get(f"{GATEWAY}/v1/recommendations/basket", params={"product_ids": pid, "limit": 20}, headers=auth(customer), timeout=60)
        assert r.status_code == 200, r.text
        return {i["product_id"]: i for i in r.json()["items"]}

    assert recommend(new), "acheter le nouveau produit doit donner des propositions"
    assert recommend(host["productId"])[new]["estimated"] is True

"""REST sur les services réels : en-tête Location sur les 201, liens HATEOAS `_links` selon l'état, et chaque lien annoncé correspond à une
opération du contrat OpenAPI."""
import re
import uuid
from pathlib import Path

import httpx
import yaml

from conftest import INVENTORY, ORDERS, PAYMENT, auth
from test_orders_service import make_product, order  # noqa: F401  (fixture réutilisée)

SPEC = yaml.safe_load((Path(__file__).resolve().parents[3] / "Backend" / "contracts" / "openapi" / "reloop-api.v1.yaml").read_text(encoding="utf-8"))
OPERATIONS = [(m.upper(), re.compile("^" + re.sub(r"\{[^}]+\}", "[^/]+", p) + "$")) for p, item in SPEC["paths"].items() for m in item
              if m in ("get", "post", "put", "patch", "delete")]


def key() -> str:
    return "rest-" + uuid.uuid4().hex


def call(base, tok, method, path, **kw):
    headers = {**auth(tok), **kw.pop("headers", {})}
    return httpx.request(method, base + path, headers=headers, timeout=30, **kw)


def assert_links_are_in_contract(body):
    assert "self" in body["_links"], body
    for rel, link in body["_links"].items():
        path = link["href"].split("?")[0]
        assert any(m == link["method"] and p.match(path) for m, p in OPERATIONS), f"{rel} -> {link} absent du contrat"


def follow(base, tok, created, expected_prefix):
    """Un 201 donne Location ; suivre cette URI rend la même ressource, dont `self` est cette URI."""
    assert created.status_code == 201, created.text
    location = created.headers["Location"]
    assert location.startswith(expected_prefix) and location == f"{expected_prefix}{created.json()['id']}", location
    r = call(base, tok, "GET", location)
    assert r.status_code == 200, r.text
    assert r.json()["id"] == created.json()["id"] and r.json()["_links"]["self"] == {"href": location, "method": "GET"}
    assert_links_are_in_contract(r.json())
    return r.json()


def test_customer_creation_gives_a_location_that_can_be_read(tokens):
    body = {"company_name": "Atelier Test REST", "email": f"rest-{uuid.uuid4().hex[:12]}@example.invalid"}
    created = call(ORDERS, tokens["sales"], "POST", "/v1/customers", json=body)
    follow(ORDERS, tokens["sales"], created, "/v1/customers/")
    assert call(ORDERS, tokens["customer"], "GET", created.headers["Location"]).status_code == 403
    assert call(ORDERS, tokens["sales"], "GET", "/v1/customers/999999999").status_code == 404


def test_order_and_payment_links_follow_the_state(tokens, make_product):
    pid = make_product(stock=3)
    k = key()
    created = order(tokens["customer"], [(pid, 1)], key=k)
    seen = follow(ORDERS, tokens["customer"], created, "/v1/orders/")
    assert seen["status"] == "PAID" and seen["_links"]["transition"]["method"] == "POST"
    replay = order(tokens["customer"], [(pid, 1)], key=k)
    assert replay.status_code == 200 and "Location" not in replay.headers, "un rejeu ne crée rien : ni 201 ni Location"
    payments = call(PAYMENT, tokens["admin"], "GET", f"/v1/payments?order_id={seen['id']}")
    assert payments.status_code == 200, payments.text
    payment = payments.json()["items"][0] if "items" in payments.json() else payments.json()
    assert payment["_links"]["order"]["href"] == f"/v1/orders/{seen['id']}"
    assert_links_are_in_contract(payment)


def test_reservation_links_change_with_its_state(tokens, make_product):
    pid = make_product(stock=3)
    order_id = 900000000 + uuid.uuid4().int % 1_000_000 + 1000
    created = call(INVENTORY, tokens["service_account"], "POST", "/v1/inventory/reservations",
                   json={"order_id": order_id, "items": [{"product_id": pid, "quantity": 1}]}, headers={"Idempotency-Key": key()})
    seen = follow(INVENTORY, tokens["service_account"], created, "/v1/inventory/reservations/")
    assert {"confirm", "release"} <= set(seen["_links"]) and "consume" not in seen["_links"]
    confirmed = call(INVENTORY, tokens["service_account"], "POST", seen["_links"]["confirm"]["href"], headers={"Idempotency-Key": key()})
    assert confirmed.status_code == 200, confirmed.text
    assert {"release", "consume"} <= set(confirmed.json()["_links"]) and "confirm" not in confirmed.json()["_links"]
    released = call(INVENTORY, tokens["service_account"], "POST", confirmed.json()["_links"]["release"]["href"], headers={"Idempotency-Key": key()})
    assert released.status_code == 200 and set(released.json()["_links"]) == {"self"}, released.text
    assert call(INVENTORY, tokens["customer"], "GET", seen["_links"]["self"]["href"]).status_code == 403


def test_unit_and_stock_line_links(tokens, make_product):
    pid = make_product(stock=2)
    line = call(INVENTORY, tokens["logistics"], "GET", f"/v1/inventory?product_id={pid}").json()["items"][0]
    assert_links_are_in_contract(line)
    assert call(INVENTORY, tokens["logistics"], "GET", line["_links"]["self"]["href"]).json()["items"][0]["product_id"] == pid

    created = call(INVENTORY, tokens["logistics"], "POST", "/v1/inventory/units",
                   json={"product_id": pid, "warehouse_id": 3, "serial_number": "SN-REST-" + uuid.uuid4().hex[:10], "origin": "test"})
    seen = follow(INVENTORY, tokens["logistics"], created, "/v1/inventory/units/")
    assert "quality-check" in seen["_links"] and "reserve" not in seen["_links"], seen["_links"]
    checked = call(INVENTORY, tokens["logistics"], "POST", seen["_links"]["quality-check"]["href"],
                   json={"check_type": "FUNCTIONAL", "result": "PASS", "grade": "A"}, headers={"Idempotency-Key": key()})
    assert checked.status_code == 201 and checked.headers["Location"] == seen["_links"]["self"]["href"], checked.text
    assert "reserve" in checked.json()["_links"]

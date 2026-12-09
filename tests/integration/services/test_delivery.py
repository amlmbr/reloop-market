"""Livraison et annulation de bout en bout (pile réelle) : ticket émis au paiement, suivi, annulation avec motif avant la prise en charge du colis
(paiement remboursé en simulation, stock rendu, événements publiés), refus après la prise en charge, rejeu sans double effet."""
import re
import time
import uuid

import httpx
import pytest

from conftest import ORDERS, PAYMENT, auth
from test_orders_service import get_order, make_product, order  # noqa: F401  (make_product est une fixture)
from test_stock_service import stock_of

TICKET = re.compile(r"^LIV-\d{8}-[A-Z0-9]{6}$")


def cancel(token, order_id, code="CHANGED_MIND", text=None):
    body = {"reason_code": code} if code else {}
    if text:
        body["reason_text"] = text
    return httpx.post(f"{ORDERS}/v1/orders/{order_id}/cancel", json=body, headers=auth(token), timeout=60)


def payment_of(tokens, order_id):
    r = httpx.get(f"{PAYMENT}/v1/payments", params={"order_id": order_id}, headers=auth(tokens["admin"]), timeout=20)
    assert r.status_code == 200, r.text
    return r.json()


def transition(tokens, order_id, target):
    r = httpx.post(f"{ORDERS}/v1/orders/{order_id}/transitions", json={"to": target}, headers=auth(tokens["logistics"]), timeout=60)
    assert r.status_code == 200, r.text
    return r.json()


def wait_cancelled(tokens, order_id, who="customer"):
    for _ in range(40):
        detail = get_order(tokens[who], order_id).json()
        if detail["status"] == "CANCELLED":
            return detail
        time.sleep(0.5)
    raise AssertionError(f"commande {order_id} jamais annulée : {detail['status']} {detail.get('saga')}")


def events(su, schema, event_type, aggregate_id):
    with su.cursor() as cur:
        cur.execute(f"SELECT count(*) FROM {schema}.outbox_events WHERE event_type = %s AND aggregate_id = %s", (event_type, str(aggregate_id)))
        return cur.fetchone()[0]


def paid_order(tokens, make_product, quantity=2, stock=5):
    pid = make_product(stock=stock)
    r = order(tokens["customer"], [(pid, quantity)])
    assert r.status_code == 201 and r.json()["status"] == "PAID", r.text
    return pid, r.json()["id"]


def test_paying_issues_a_ticket_and_the_tracking_follows_the_logistics(tokens, make_product):
    _, oid = paid_order(tokens, make_product)
    detail = get_order(tokens["customer"], oid).json()
    shipment = detail["shipment"]
    assert TICKET.match(shipment["ticket_number"]) and shipment["status"] == "TICKET_ISSUED" and shipment["can_cancel"] is True
    assert [e["code"] for e in shipment["events"]] == ["TICKET_ISSUED"] and "cancel" in detail["_links"]
    listed = httpx.get(f"{ORDERS}/v1/orders", params={"page_size": 100}, headers=auth(tokens["customer"]), timeout=20).json()["items"]
    assert next(o for o in listed if o["id"] == oid)["ticket_number"] == shipment["ticket_number"]

    transition(tokens, oid, "PREPARING")
    assert get_order(tokens["customer"], oid).json()["shipment"]["can_cancel"] is True          # en préparation : encore annulable
    transition(tokens, oid, "SHIPPED")
    shipped = get_order(tokens["customer"], oid).json()["shipment"]
    assert shipped["status"] == "PICKED_UP" and shipped["can_cancel"] is False and shipped["picked_up_at"]
    transition(tokens, oid, "DELIVERED")
    done = get_order(tokens["customer"], oid).json()["shipment"]
    assert done["status"] == "DELIVERED" and [e["code"] for e in done["events"]] == ["TICKET_ISSUED", "PREPARING", "PICKED_UP", "DELIVERED"]


def test_cancelling_before_pickup_refunds_releases_stock_and_records_the_reason(tokens, make_product, su):
    pid, oid = paid_order(tokens, make_product, quantity=2, stock=5)
    assert (stock_of(tokens["analyst"], pid)["quantity_on_hand"], stock_of(tokens["analyst"], pid)["quantity_reserved"]) == (5, 2)

    r = cancel(tokens["customer"], oid, "WRONG_PRODUCT", "Commandé pour le mauvais modèle")
    assert r.status_code == 200, r.text
    detail = wait_cancelled(tokens, oid)
    shipment = detail["shipment"]
    assert shipment["status"] == "CANCELLED" and shipment["can_cancel"] is False
    assert (shipment["cancel_reason_code"], shipment["cancel_reason_text"]) == ("WRONG_PRODUCT", "Commandé pour le mauvais modèle")
    assert [e["code"] for e in shipment["events"]][-2:] == ["CANCEL_REQUESTED", "CANCELLED"]
    assert [h["to_status"] for h in detail["history"]][-2:] == ["CANCELLING", "CANCELLED"]
    assert payment_of(tokens, oid)["status"] == "REFUNDED"
    after = stock_of(tokens["analyst"], pid)
    assert (after["quantity_on_hand"], after["quantity_reserved"]) == (5, 0), "stock rendu, rien n'a été expédié"
    assert events(su, "orders", "order.cancelled", oid) == 1 and events(su, "payments", "payment.refunded", payment_of(tokens, oid)["id"]) == 1


def test_cancelling_is_refused_after_pickup_for_other_customers_and_without_a_valid_reason(tokens, make_product):
    pid, oid = paid_order(tokens, make_product)
    assert cancel(tokens["customer_b"], oid).status_code == 404                                  # la commande d'un autre est introuvable
    assert cancel(tokens["analyst"], oid).status_code == 403
    assert cancel(tokens["customer"], oid, code=None).status_code == 422                         # motif obligatoire
    assert cancel(tokens["customer"], oid, "PAS_UN_MOTIF").status_code == 422
    assert cancel(tokens["customer"], oid, "OTHER").status_code == 422                           # « autre » exige un texte
    assert cancel(tokens["customer"], oid, "OTHER", "x" * 301).status_code == 422
    assert get_order(tokens["customer"], oid).json()["status"] == "PAID", "aucune de ces demandes n'a changé la commande"

    transition(tokens, oid, "PREPARING")
    transition(tokens, oid, "SHIPPED")
    late = cancel(tokens["customer"], oid)
    assert late.status_code == 409 and late.json()["code"] == "NOT_CANCELLABLE" and "livreur" in late.json()["detail"]
    assert get_order(tokens["customer"], oid).json()["status"] == "SHIPPED"

    declined = order(tokens["customer"], [(pid, 1)], simulate="decline")
    assert declined.json()["status"] == "PAYMENT_FAILED"
    assert cancel(tokens["customer"], declined.json()["id"]).status_code == 409                  # jamais payée : pas d'envoi, rien à rembourser


def test_cancelling_twice_refunds_and_releases_once(tokens, make_product, su):
    pid, oid = paid_order(tokens, make_product, quantity=2, stock=5)
    assert cancel(tokens["customer"], oid, "DELIVERY_TOO_LONG").status_code == 200
    wait_cancelled(tokens, oid)
    again = cancel(tokens["customer"], oid, "DELIVERY_TOO_LONG")
    assert again.status_code == 200 and again.json()["status"] == "CANCELLED"
    after = stock_of(tokens["analyst"], pid)
    assert (after["quantity_on_hand"], after["quantity_reserved"]) == (5, 0), "stock rendu une seule fois"
    assert events(su, "orders", "order.cancelled", oid) == 1


def test_refunding_twice_with_the_same_key_refunds_once(tokens, make_product, su):
    _, oid = paid_order(tokens, make_product)
    payment_id = payment_of(tokens, oid)["id"]
    headers = {**auth(tokens["service_account"]), "Idempotency-Key": "refund-" + uuid.uuid4().hex}
    first = httpx.post(f"{PAYMENT}/v1/payments/{payment_id}/refund", json={"reason": "ORDER_CANCELLED"}, headers=headers, timeout=20)
    second = httpx.post(f"{PAYMENT}/v1/payments/{payment_id}/refund", json={"reason": "ORDER_CANCELLED"}, headers=headers, timeout=20)
    assert first.status_code == 200 and first.json()["status"] == "REFUNDED"
    assert second.status_code == 200 and second.headers.get("Idempotent-Replay") == "true"
    other_key = {**auth(tokens["service_account"]), "Idempotency-Key": "refund-" + uuid.uuid4().hex}
    assert httpx.post(f"{PAYMENT}/v1/payments/{payment_id}/refund", json={"reason": "ORDER_CANCELLED"}, headers=other_key, timeout=20).json()["status"] == "REFUNDED"
    assert events(su, "payments", "payment.refunded", payment_id) == 1, "trois demandes, un seul remboursement"

    declined = order(tokens["customer"], [(make_product(stock=3), 1)], simulate="decline")
    declined_payment = payment_of(tokens, declined.json()["id"])["id"]
    refused = httpx.post(f"{PAYMENT}/v1/payments/{declined_payment}/refund", json={"reason": "ORDER_CANCELLED"}, headers=other_key, timeout=20)
    assert refused.status_code == 409 and refused.json()["code"] == "NOT_REFUNDABLE"
    assert httpx.post(f"{PAYMENT}/v1/payments/{payment_id}/refund", json={"reason": "ORDER_CANCELLED"}, headers=auth(tokens["customer"]), timeout=20).status_code == 403

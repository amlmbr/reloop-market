"""Paiement par page hébergée (Stripe, mode test) de bout en bout sur la pile réelle : session, page de paiement, retour, relecture, remboursement, webhook signé.

Ces tests ne tournent que lorsque payment-service utilise Stripe : par défaut le paiement est SIMULÉ et ils sont ignorés. Pour les lancer SANS compte Stripe, avec le faux
serveur local (scripts/stripe_stub.py, qui n'est PAS Stripe) :
    RELOOP_PAYMENT_PROVIDER=stripe STRIPE_SECRET_KEY=sk_test_stub STRIPE_API_BASE_URL=http://stripe-stub:8095 STRIPE_WEBHOOK_SECRET=whsec_stub \\
        docker compose --profile core --profile stripe-stub up -d --build payment-service stripe-stub
Avec le vrai Stripe (clés de TEST dans .env), le même circuit se joue sur la page de Stripe : la carte se saisit à la main (4242 4242 4242 4242).
"""
import hashlib
import hmac
import re
import time
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest

from conftest import ORDERS, PAYMENT, auth
from test_orders_service import get_order, make_product, order  # noqa: F401  (make_product est une fixture)

STUB = "http://127.0.0.1:19095"
WEBHOOK_SECRET = "whsec_stub"


def stub_up() -> bool:
    try:
        return httpx.get(f"{STUB}/health", timeout=3).status_code == 200
    except httpx.HTTPError:
        return False


@pytest.fixture()
def pending_order(tokens, make_product):
    """Commande créée par le client A et en attente de paiement (page de paiement non encore ouverte). Ignoré si le paiement est simulé."""
    if not stub_up():
        pytest.skip("faux serveur Stripe absent (profil stripe-stub)")
    pid = make_product(stock=5)
    r = order(tokens["customer"], [(pid, 1)])
    assert r.status_code == 201, r.text
    if r.json()["status"] == "PAID":
        pytest.skip("paiement simulé : aucune page de paiement (RELOOP_PAYMENT_PROVIDER=stripe requis)")
    assert r.json()["status"] == "PAYMENT_PENDING", r.text
    return r.json()["id"]


def session(token, order_id, platform="web"):
    return httpx.post(f"{ORDERS}/v1/orders/{order_id}/payment-session", json={"platform": platform}, headers=auth(token), timeout=30)


def check(token, order_id):
    return httpx.post(f"{ORDERS}/v1/orders/{order_id}/payment-check", headers=auth(token), timeout=60)


def pay_on_hosted_page(url, card="4242 4242 4242 4242"):
    """Remplit la page de paiement comme le ferait le client (le faux serveur accepte les cartes de test de Stripe)."""
    assert "/pay/" in url, url
    return httpx.post(url, data={"card": card, "exp": "12 / 34", "cvc": "123"}, timeout=20, follow_redirects=False)


def payment_of(tokens, order_id):
    r = httpx.get(f"{PAYMENT}/v1/payments", params={"order_id": order_id}, headers=auth(tokens["admin"]), timeout=20)
    assert r.status_code == 200, r.text
    return r.json()


def wait_status(tokens, order_id, status, who="customer", timeout=30):
    for _ in range(int(timeout * 2)):
        d = get_order(tokens[who], order_id).json()
        if d["status"] == status:
            return d
        time.sleep(0.5)
    raise AssertionError(f"commande {order_id} : {d['status']} au lieu de {status}")


def test_the_order_waits_for_payment_then_the_hosted_page_pays_it(tokens, pending_order):
    s = session(tokens["customer"], pending_order)
    assert s.status_code == 200, s.text
    body = s.json()
    assert body["provider"] == "STRIPE" and "/pay/cs_test_" in body["checkout_url"] and body["checkout_expires_at"]
    assert check(tokens["customer"], pending_order).json()["status"] == "PAYMENT_PENDING", "rien n'est payé tant que la page n'a pas été remplie"
    r = pay_on_hosted_page(body["checkout_url"])
    assert r.status_code == 303 and re.search(r"result=success&session_id=cs_test_", r.headers["location"])
    done = check(tokens["customer"], pending_order).json()
    assert done["status"] == "PAID" and done["shipment"]["ticket_number"].startswith("LIV-"), done
    p = payment_of(tokens, pending_order)
    assert p["status"] == "SUCCEEDED" and p["provider"] == "STRIPE" and p["provider_reference"].startswith("pi_test_") and p["checkout_url"] is None


def test_a_declined_card_keeps_the_order_waiting_and_the_next_card_pays(tokens, pending_order):
    url = session(tokens["customer"], pending_order).json()["checkout_url"]
    refused = pay_on_hosted_page(url, "4000 0000 0000 9995")
    assert refused.status_code == 200 and "insufficient funds" in refused.text
    assert check(tokens["customer"], pending_order).json()["status"] == "PAYMENT_PENDING"
    assert pay_on_hosted_page(url).status_code == 303
    assert check(tokens["customer"], pending_order).json()["status"] == "PAID"


def test_the_payment_session_is_replayed_not_duplicated(tokens, pending_order):
    first = session(tokens["customer"], pending_order).json()
    again = session(tokens["customer"], pending_order).json()
    assert first["checkout_url"] == again["checkout_url"], "une session encore valable est renvoyée telle quelle"
    assert session(tokens["customer"], pending_order, "native").json()["checkout_url"] == first["checkout_url"]


def test_payment_sessions_asked_at_once_create_one_session(tokens, pending_order):
    with ThreadPoolExecutor(8) as ex:
        results = list(ex.map(lambda _: session(tokens["customer"], pending_order), range(8)))
    assert {r.status_code for r in results} == {200}
    assert len({r.json()["checkout_url"] for r in results}) == 1, "une seule session créée chez le fournisseur"


def test_checking_the_payment_twice_pays_once(tokens, pending_order):
    pay_on_hosted_page(session(tokens["customer"], pending_order).json()["checkout_url"])
    first = check(tokens["customer"], pending_order).json()
    second = check(tokens["customer"], pending_order).json()
    assert first["status"] == second["status"] == "PAID" and first["shipment"]["ticket_number"] == second["shipment"]["ticket_number"]
    assert payment_of(tokens, pending_order)["attempts"] == [{"attempt_no": 1, "status": "SUCCEEDED", "is_business_retry": False}]


def test_payment_checks_sent_at_once_pay_once(tokens, pending_order):
    pay_on_hosted_page(session(tokens["customer"], pending_order).json()["checkout_url"])
    with ThreadPoolExecutor(8) as ex:
        results = list(ex.map(lambda _: check(tokens["customer"], pending_order), range(8)))
    assert {r.status_code for r in results} == {200}
    d = wait_status(tokens, pending_order, "PAID")
    assert d["shipment"]["ticket_number"]
    assert payment_of(tokens, pending_order)["status"] == "SUCCEEDED"


def test_cancelling_a_paid_stripe_order_refunds_through_the_provider(tokens, pending_order):
    pay_on_hosted_page(session(tokens["customer"], pending_order).json()["checkout_url"])
    assert check(tokens["customer"], pending_order).json()["status"] == "PAID"
    r = httpx.post(f"{ORDERS}/v1/orders/{pending_order}/cancel", json={"reason_code": "CHANGED_MIND"}, headers=auth(tokens["customer"]), timeout=60)
    assert r.status_code == 200, r.text
    wait_status(tokens, pending_order, "CANCELLED")
    p = payment_of(tokens, pending_order)
    assert p["status"] == "REFUNDED" and p["provider"] == "STRIPE"


def test_another_customer_cannot_get_the_payment_page(tokens, pending_order):
    assert session(tokens["customer_b"], pending_order).status_code == 404
    assert check(tokens["customer_b"], pending_order).status_code == 404
    assert httpx.post(f"{ORDERS}/v1/orders/{pending_order}/payment-session", json={"platform": "web"}, timeout=20).status_code == 401


def test_a_paid_order_has_no_payment_page(tokens, pending_order):
    pay_on_hosted_page(session(tokens["customer"], pending_order).json()["checkout_url"])
    check(tokens["customer"], pending_order)
    again = session(tokens["customer"], pending_order)
    assert again.status_code == 409 and again.json()["code"] == "NO_PAYMENT_DUE"


def signed(payload: str, ts: int | None = None, secret: str = WEBHOOK_SECRET) -> str:
    ts = ts or int(time.time())
    return f"t={ts},v1=" + hmac.new(secret.encode(), f"{ts}.{payload}".encode(), hashlib.sha256).hexdigest()


def webhook(payload: str, signature: str | None):
    h = {"Content-Type": "application/json"}
    if signature:
        h["Stripe-Signature"] = signature
    return httpx.post(f"{PAYMENT}/v1/payments/webhooks/stripe", content=payload, headers=h, timeout=20)


def test_the_webhook_needs_a_valid_signature_and_settles_the_payment(tokens, pending_order):
    url = session(tokens["customer"], pending_order).json()["checkout_url"]
    sid = re.search(r"(cs_test_\w+)", url).group(1)
    event = '{"id":"evt_test_1","type":"checkout.session.completed","data":{"object":{"object":"checkout.session","id":"%s"}}}' % sid
    assert webhook(event, None).status_code == 400, "sans signature"
    assert webhook(event, signed(event, secret="whsec_autre")).status_code == 400, "mauvais secret"
    assert webhook(event, signed(event, ts=int(time.time()) - 4000)).status_code == 400, "message trop ancien : rejeu refusé"
    pay_on_hosted_page(url)
    assert webhook(event, signed(event)).status_code == 204
    assert payment_of(tokens, pending_order)["status"] == "SUCCEEDED", "le webhook règle le paiement sans attendre le retour du client"
    assert webhook(event, signed(event)).status_code == 204, "rejouer le même événement est sans effet"
    assert check(tokens["customer"], pending_order).json()["status"] == "PAID"

"""payment-service (paiement SIMULÉ) : droits, idempotence, refus, résultat inconnu, réponse perdue, pas de double paiement."""
import itertools
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest

from conftest import PAYMENT, auth, q

_oid = itertools.count(900001000)


def k() -> str:
    return "t-" + uuid.uuid4().hex


def pay(tok, order_id, amount=10000, key=None, simulate=None, retry=None, currency="EUR", timeout=20):
    h = {**auth(tok), "Idempotency-Key": key or k()}
    if simulate:
        h["X-Simulate"] = simulate
    body = {"order_id": order_id, "amount_cents": amount, "currency": currency}
    if retry is not None:
        body["business_retry"] = retry
    return httpx.post(f"{PAYMENT}/v1/payments", json=body, headers=h, timeout=timeout)


def attempts_in_db(su, order_id):
    return q(su, """SELECT a.attempt_no, a.status, a.is_business_retry FROM payments.payment_attempts a
                    JOIN payments.payments p ON p.id = a.payment_id WHERE p.order_id = %s ORDER BY a.attempt_no""", (order_id,))


def test_401_and_403(tokens):
    assert httpx.post(f"{PAYMENT}/v1/payments", json={}, timeout=10).status_code == 401
    assert pay("pas-un-jeton", 1).status_code == 401
    assert pay(tokens["id_token"], 1).status_code == 401
    for role in ("analyst", "logistics", "sales", "customer", "catalog_manager"):
        r = pay(tokens[role], next(_oid))
        assert r.status_code == 403 and r.json()["code"] == "FORBIDDEN", role
    assert httpx.get(f"{PAYMENT}/v1/payments", params={"order_id": 1}, headers=auth(tokens["customer"]), timeout=10).status_code == 403


def test_successful_simulated_payment(tokens, su):
    oid = next(_oid)
    r = pay(tokens["service_account"], oid, 12345)
    assert r.status_code == 201
    p = r.json()
    assert p["status"] == "SUCCEEDED" and p["provider"] == "SIMULATED" and p["provider_reference"].startswith("SIM-")
    assert p["amount_cents"] == 12345 and p["currency"] == "EUR" and [(a["attempt_no"], a["status"]) for a in p["attempts"]] == [(1, "SUCCEEDED")]
    assert "card" not in str(p).lower()
    ev = q(su, "SELECT event_type, payload->>'provider' FROM payments.outbox_events WHERE payload->>'order_id' = %s", (str(oid),))
    assert ev == [("payment.succeeded", "SIMULATED")], "événement écrit dans la même transaction"


def test_amount_above_limit_is_declined_with_reason(tokens, su):
    oid = next(_oid)
    p = pay(tokens["service_account"], oid, 2_000_001).json()
    assert p["status"] == "DECLINED" and p["provider_reference"] is None
    assert q(su, "SELECT decline_reason FROM payments.payment_attempts a JOIN payments.payments p ON p.id=a.payment_id WHERE p.order_id=%s", (oid,)) == [("AMOUNT_LIMIT_SIMULATED",)]
    assert q(su, "SELECT event_type FROM payments.outbox_events WHERE payload->>'order_id' = %s", (str(oid),)) == [("payment.declined",)]


def test_technical_repeat_with_same_key_creates_no_new_attempt(tokens, su):
    oid, key = next(_oid), k()
    a = pay(tokens["service_account"], oid, key=key)
    b = pay(tokens["service_account"], oid, key=key)
    assert a.status_code == 201 and b.status_code == 200 and b.headers.get("idempotent-replay") == "true"
    assert a.json()["id"] == b.json()["id"] and len(attempts_in_db(su, oid)) == 1


def test_same_key_different_amount_is_a_conflict(tokens):
    oid, key = next(_oid), k()
    assert pay(tokens["service_account"], oid, 100, key=key).status_code == 201
    r = pay(tokens["service_account"], oid, 200, key=key)
    assert r.status_code == 409 and r.json()["code"] == "IDEMPOTENCY_KEY_REUSED"


def test_new_key_after_success_is_refused_not_charged_twice(tokens, su):
    oid = next(_oid)
    assert pay(tokens["service_account"], oid).status_code == 201
    r = pay(tokens["service_account"], oid)
    assert r.status_code == 409 and r.json()["code"] == "ALREADY_PAID"
    assert len(attempts_in_db(su, oid)) == 1


def test_retry_after_decline_must_be_explicit_and_is_identified(tokens, su):
    oid = next(_oid)
    assert pay(tokens["service_account"], oid, simulate="decline").json()["status"] == "DECLINED"
    r = pay(tokens["service_account"], oid)  # nouvelle clé SANS business_retry : refusé
    assert r.status_code == 409 and r.json()["code"] == "PAYMENT_ALREADY_DECLINED"
    r = pay(tokens["service_account"], oid, retry=True)
    assert r.status_code == 201 and r.json()["status"] == "SUCCEEDED"
    assert attempts_in_db(su, oid) == [(1, "DECLINED", False), (2, "SUCCEEDED", True)]


def test_unknown_result_is_not_a_refusal_and_is_resolved_by_consultation(tokens, su):
    oid = next(_oid)
    p = pay(tokens["service_account"], oid, simulate="unknown").json()
    assert p["status"] == "UNKNOWN", "résultat inconnu : ni succès ni refus"
    again = pay(tokens["service_account"], oid)
    assert again.status_code == 409 and again.json()["code"] == "PAYMENT_IN_PROGRESS", "pas de seconde tentative pendant l'incertitude"
    got = httpx.get(f"{PAYMENT}/v1/payments", params={"order_id": oid}, headers=auth(tokens["service_account"]), timeout=10).json()
    assert got["status"] == "SUCCEEDED" and got["id"] == p["id"]
    assert attempts_in_db(su, oid) == [(1, "SUCCEEDED", False)], "une seule tentative, un seul paiement"
    assert httpx.get(f"{PAYMENT}/v1/payments/{p['id']}", headers=auth(tokens["admin"]), timeout=10).json()["status"] == "SUCCEEDED"


def test_lost_response_payment_is_committed_and_not_duplicated(tokens, su):
    """La réponse est lente (timeout côté appelant) mais le paiement est validé : la consultation le retrouve, jamais de doublon."""
    oid, key = next(_oid), k()
    with pytest.raises(httpx.TimeoutException):
        pay(tokens["service_account"], oid, key=key, simulate="slow-success", timeout=1.5)
    got = httpx.get(f"{PAYMENT}/v1/payments", params={"order_id": oid}, headers=auth(tokens["service_account"]), timeout=10).json()
    assert got["status"] == "SUCCEEDED"
    replay = pay(tokens["service_account"], oid, key=key)
    assert replay.status_code == 200 and replay.json()["id"] == got["id"]
    assert len(attempts_in_db(su, oid)) == 1
    time.sleep(3.5)  # laisse finir le sommeil de la requête abandonnée


def test_concurrent_payments_for_one_order_charge_once(tokens, su):
    oid = next(_oid)
    with ThreadPoolExecutor(8) as pool:
        results = list(pool.map(lambda _: pay(tokens["service_account"], oid), range(8)))
    assert sorted(r.status_code for r in results).count(201) == 1
    assert {r.json().get("code") for r in results if r.status_code == 409} <= {"PAYMENT_IN_PROGRESS", "ALREADY_PAID"}
    assert attempts_in_db(su, oid) == [(1, "SUCCEEDED", False)]


def test_validation_errors(tokens):
    sa = tokens["service_account"]
    assert pay(sa, next(_oid), amount=0).status_code == 422
    assert pay(sa, next(_oid), currency="eur").status_code == 422
    r = httpx.post(f"{PAYMENT}/v1/payments", json={"order_id": 1, "amount_cents": 1, "currency": "EUR"}, headers=auth(sa), timeout=10)
    assert r.status_code == 422, "Idempotency-Key obligatoire"
    assert httpx.get(f"{PAYMENT}/v1/payments/{uuid.uuid4()}", headers=auth(sa), timeout=10).status_code == 404
    assert httpx.get(f"{PAYMENT}/v1/payments", params={"order_id": 999999999}, headers=auth(sa), timeout=10).status_code == 404


def test_no_card_data_exists_in_the_schema(su):
    cols = {r[0] for r in q(su, "SELECT column_name FROM information_schema.columns WHERE table_schema='payments'")}
    assert not [c for c in cols if any(x in c for x in ("card", "pan", "cvv", "iban"))]

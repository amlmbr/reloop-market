"""Chantier 1 de l'audit : l'ENVELOPPE d'un événement ne doit pas garder l'identifiant du client (`aggregate_id = cart:<id>`), ni dans staging/curated (colonne typée) ni dans la quarantaine.
Les identités sont FICTIVES. Ces tests échouaient avant la correction (la colonne `aggregate_id` recopiait la valeur brute)."""
import json
import re

import pseudonym as ps

CART = {"event_id": "11111111-1111-4111-8111-111111111111", "event_type": "cart.updated", "schema_version": 1, "occurred_at": "2026-12-18T10:00:00Z",
        "aggregate_id": "cart:42", "correlation_id": "corr-abc-123", "payload": {"customer_id": 42, "items_count": 2}}


def test_the_cart_aggregate_id_carries_the_customer_code_not_the_customer_id():
    out = ps.aggregate_code("cart.updated", "cart:42")
    assert out == "cart:" + ps.customer_code(42)
    assert "42" not in out.replace(ps.customer_code(42), "")


def test_other_business_keys_are_kept_so_analytic_links_stay_stable():
    for event_type, agg in (("order.created", "1001"), ("stock.movement", "15700:3"), ("reservation.created", "55"), ("payment.succeeded", "9f2c")):
        assert ps.aggregate_code(event_type, agg) == agg


def test_a_second_pass_does_not_hash_the_code_again():
    once = ps.aggregate_code("cart.updated", "cart:42")
    assert ps.aggregate_code("cart.updated", once) == once


def test_the_same_customer_gives_the_same_aggregate_code_and_two_customers_differ():
    assert ps.aggregate_code("cart.updated", "cart:42") == ps.aggregate_code("cart.updated", "cart: 42 ".strip())
    assert ps.aggregate_code("cart.updated", "cart:42") != ps.aggregate_code("cart.updated", "cart:43")


def test_a_cart_aggregate_code_matches_the_payload_customer_code_for_the_analytic_link():
    env = json.loads(ps.redact_text(json.dumps(CART)))
    assert env["payload"]["customer_code"] == ps.customer_code(42)
    assert env["aggregate_id"] == "cart:" + env["payload"]["customer_code"]


def test_the_quarantine_envelope_is_cleaned_in_every_field():
    env = dict(CART, correlation_id="req from alice.martin@example.invalid")
    out = ps.redact_text(json.dumps(env))
    assert "cart:42" not in out and "alice.martin@example.invalid" not in out and '"customer_id"' not in out


def test_the_correlation_id_is_scanned_for_an_email_but_kept_otherwise():
    assert ps.scalar_text("corr-abc-123") == "corr-abc-123"
    assert "example.invalid" not in ps.scalar_text("a@example.invalid")


def test_an_unreadable_message_keeps_a_diagnostic_without_any_content():
    raw = "customer_id=42 contact alice.martin@example.invalid {{{ pas du json"
    out = json.loads(ps.redact_unreadable(raw))
    assert out["unreadable"] is True and out["bytes"] == len(raw.encode("utf-8"))
    assert re.fullmatch(r"[0-9a-f]{24}", out["keyed_digest"])
    assert set(out) == {"unreadable", "bytes", "keyed_digest"}          # aucun fragment du message, seulement longueur et empreinte
    assert ps.redact_unreadable(raw) == ps.redact_unreadable(raw)            # même contenu, même empreinte : le diagnostic reste possible

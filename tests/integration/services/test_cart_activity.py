"""Activité du panier (ADR-039) sur la vraie pile : orders-service, Keycloak, PostgreSQL et passerelle NGINX.

Prouve : seul un client connecté signale son panier (401 sans jeton, 403 pour le personnel), le client est celui du JETON (aucun identifiant accepté), l'événement
`cart.updated` est écrit dans l'outbox du service sans prix ni nom de produit, une liste vide signifie « panier vidé », une même clé n'écrit qu'un événement
(envois successifs ET simultanés), une même clé avec un autre panier est refusée (409), et les paniers invalides sont refusés (422).
Chaque test termine par un panier vidé : un panier laissé plein finirait, au bout de 30 minutes, en alerte « panier abandonné » pour le client de démonstration."""
import base64
import concurrent.futures
import json
import random
import uuid
from datetime import datetime, timedelta, timezone

import pytest

from conftest import ORDERS, auth, q
from test_nginx_gateway import GATEWAY, gw  # noqa: F401  (GATEWAY : adresse de la passerelle)

PATH = "/v1/carts/activity"


def key() -> str:
    return "cart-" + uuid.uuid4().hex


def cart(units_a: int, units_b: int) -> dict:
    return {"items": [{"product_id": 11, "quantity": units_a}, {"product_id": 12, "quantity": units_b}]}


def unique_cart() -> tuple[dict, int]:
    """Un panier dont le nombre total d'unités (entre 2 000 et 19 998) identifie les événements de CE test dans l'outbox."""
    a, b = random.randint(1000, 9999), random.randint(1000, 9999)
    return cart(a, b), a + b


def events(su, units: int) -> list[dict]:
    rows = q(su, "SELECT aggregate_id, payload FROM orders.outbox_events WHERE event_type = 'cart.updated' AND (payload->>'units')::bigint = %s", (units,))
    return [{"aggregate_id": r[0], **r[1]} for r in rows]


def post(token, body, k=None, headers=None, path=PATH):
    return gw(token, "POST", path, json=body, headers={"Idempotency-Key": k or key(), **(headers or {})})


def customer_id_of(su, token) -> int:
    """Client commercial lié au jeton (claim sub -> orders.customers.auth_subject) : la vérité que l'événement doit porter."""
    sub = json.loads(base64.urlsafe_b64decode(token.split(".")[1] + "=="))["sub"]
    return q(su, "SELECT id FROM orders.customers WHERE auth_subject = %s", (sub,))[0][0]


def empty_the_cart(tokens):
    assert post(tokens["customer"], {"items": []}).status_code == 202


def test_only_a_signed_in_customer_can_report_a_cart(tokens):
    body, _ = unique_cart()
    assert post(None, body).status_code == 401
    for role in ("admin", "sales", "analyst", "logistics", "catalog_manager", "courier", "service_account"):
        assert post(tokens[role], body).status_code == 403, role


def test_the_event_names_the_customer_of_the_token_and_carries_no_price(tokens, su):
    body, units = unique_cart()
    # un identifiant de client fourni par le frontend ne change rien : le client est celui du jeton
    r = post(tokens["customer"], {**body, "customer_id": 999999})
    try:
        assert r.status_code == 202 and r.json() == {"items_count": 2, "units": units}
        (ev,) = events(su, units)
        assert ev["aggregate_id"].startswith("cart:") and ev["customer_id"] == int(ev["aggregate_id"].split(":")[1]) != 999999
        assert ev["items_count"] == 2 and set(ev) == {"aggregate_id", "customer_id", "items_count", "units"}      # ni prix, ni nom, ni référence
    finally:
        empty_the_cart(tokens)


def test_an_empty_list_means_the_cart_was_emptied(tokens, su):
    r = post(tokens["customer"], {"items": []})
    assert r.status_code == 202 and r.json() == {"items_count": 0, "units": 0}
    last = q(su, "SELECT payload FROM orders.outbox_events WHERE event_type = 'cart.updated' ORDER BY occurred_at DESC, created_at DESC LIMIT 1")[0][0]
    assert last["items_count"] == 0 and last["units"] == 0


def test_two_customers_get_two_different_carts(tokens, su):
    body, units = unique_cart()
    try:
        assert post(tokens["customer"], body).status_code == 202 and post(tokens["customer_b"], body).status_code == 202
        a, b = events(su, units)
        assert a["customer_id"] != b["customer_id"] and a["aggregate_id"] != b["aggregate_id"]
    finally:
        empty_the_cart(tokens)
        assert post(tokens["customer_b"], {"items": []}).status_code == 202


def test_the_same_cart_signal_sent_twice_writes_one_event(tokens, su):
    body, units = unique_cart()
    k = key()
    try:
        first, again = post(tokens["customer"], body, k), post(tokens["customer"], body, k)
        assert first.status_code == 202 and again.status_code == 200 and again.headers["Idempotent-Replay"] == "true"
        assert again.json() == first.json()
        assert len(events(su, units)) == 1
        assert post(tokens["customer"], cart(1, 1), k).status_code == 409           # même clé, autre panier : refusé, rien n'est écrit
        assert len(events(su, units)) == 1
    finally:
        empty_the_cart(tokens)


def test_the_same_cart_signal_sent_at_once_writes_one_event(tokens, su):
    body, units = unique_cart()
    k = key()
    try:
        with concurrent.futures.ThreadPoolExecutor(8) as pool:
            codes = [f.result().status_code for f in [pool.submit(post, tokens["customer"], body, k) for _ in range(8)]]
        assert set(codes) <= {202, 200, 409} and codes.count(202) == 1, codes
        assert len(events(su, units)) == 1
    finally:
        empty_the_cart(tokens)


@pytest.mark.parametrize("body", [
    {"items": [{"product_id": 11, "quantity": 1}, {"product_id": 11, "quantity": 2}]},          # un produit une seule fois
    {"items": [{"product_id": 11, "quantity": 0}]},
    {"items": [{"product_id": 11, "quantity": 10001}]},
    {"items": [{"product_id": 0, "quantity": 1}]},
    {"items": [{"product_id": i, "quantity": 1} for i in range(1, 52)]},                         # 51 lignes
    {},                                                                                          # liste absente
])
def test_invalid_carts_are_refused_and_write_nothing(tokens, su, body):
    before = q(su, "SELECT count(*) FROM orders.outbox_events WHERE event_type = 'cart.updated'")[0][0]
    assert post(tokens["customer"], body).status_code == 422
    assert q(su, "SELECT count(*) FROM orders.outbox_events WHERE event_type = 'cart.updated'")[0][0] == before


def test_the_idempotency_key_is_required_and_bounded(tokens):
    body, _ = unique_cart()
    assert gw(tokens["customer"], "POST", PATH, json=body).status_code in (400, 422)
    assert post(tokens["customer"], body, "court").status_code == 422


def test_the_client_cannot_impose_an_identity_an_event_id_or_a_date(tokens, su):
    """Tout ce qui décide de QUI et de QUAND vient du serveur : identifiant de client, date, événement, agrégat, corrélation, marque « synthétique » et en-têtes d'identité fournis par le client sont ignorés."""
    me = customer_id_of(su, tokens["customer"])
    forged_event = str(uuid.uuid4())
    for via, send in (("passerelle", lambda b, h, p: post(tokens["customer"], b, headers=h, path=p)),
                      ("service direct", lambda b, h, p: __import__("httpx").post(ORDERS + p, json=b, headers={**auth(tokens["customer"]), "Idempotency-Key": key(), **h}, timeout=30))):
        body, units = unique_cart()
        forged = {**body, "customer_id": 999999, "occurred_at": "2020-01-01T00:00:00Z", "event_id": forged_event, "aggregate_id": "cart:1", "correlation_id": "forged",
                  "synthetic": True, "event_type": "order.created"}
        headers = {"X-Auth-Sub": "quelqu-un-d-autre", "X-Auth-Roles": "admin", "X-Customer-Id": "1", "X-Forwarded-For": "10.9.9.9"}
        before = datetime.now(timezone.utc) - timedelta(seconds=5)
        try:
            r = send(forged, headers, PATH + "?customer_id=1&occurred_at=2020-01-01T00:00:00Z")
            assert r.status_code == 202, (via, r.text)
            (row,) = q(su, "SELECT event_id::text, event_type, aggregate_id, occurred_at, correlation_id, payload FROM orders.outbox_events "
                           "WHERE event_type = 'cart.updated' AND (payload->>'units')::bigint = %s", (units,))
            event_id, etype, aggregate, occurred, correlation, payload = row
            assert etype == "cart.updated" and aggregate == f"cart:{me}" and payload["customer_id"] == me, via          # le client du JETON, quoi qu'on envoie
            assert event_id != forged_event and correlation != "forged", via
            assert before <= occurred <= datetime.now(timezone.utc) + timedelta(seconds=5), (via, occurred)             # l'heure du serveur, pas celle fournie
            assert "synthetic" not in payload and set(payload) == {"customer_id", "items_count", "units"}, via
        finally:
            empty_the_cart(tokens)


def test_a_customer_cannot_read_or_change_another_customers_cart(tokens, su):
    """Il n'existe aucune lecture de panier : seule l'écriture du SIEN. Chaque client n'écrit que sous sa propre identité, l'alerte n'est lisible d'aucun client."""
    a, b = customer_id_of(su, tokens["customer"]), customer_id_of(su, tokens["customer_b"])
    assert a != b
    body_a, units_a = unique_cart()
    body_b, units_b = unique_cart()
    try:
        assert post(tokens["customer"], body_a).status_code == 202 and post(tokens["customer_b"], body_b).status_code == 202
        (ev_a,), (ev_b,) = events(su, units_a), events(su, units_b)
        assert ev_a["customer_id"] == a and ev_b["customer_id"] == b, "chacun sous sa propre identité"
        assert not any(e["customer_id"] == b for e in events(su, units_a)) and not any(e["customer_id"] == a for e in events(su, units_b))
        for who in ("customer", "customer_b"):
            for method, path in (("GET", PATH), ("GET", f"/v1/carts/{a}"), ("GET", f"/v1/carts/{b}"), ("GET", "/v1/carts"), ("DELETE", f"/v1/carts/{a}"), ("PUT", PATH)):
                assert gw(tokens[who], method, path).status_code in (404, 405), (who, method, path)                   # aucune route de lecture ni de modification d'un panier
            assert gw(tokens[who], "GET", "/v1/alert-incidents").status_code == 403                                      # l'alerte n'est lisible d'aucun client
    finally:
        empty_the_cart(tokens)
        assert post(tokens["customer_b"], {"items": []}).status_code == 202


def test_two_tabs_of_the_same_customer_write_independently_and_no_signal_is_lost_or_merged(tokens, su):
    """Deux onglets envoient en même temps des états DIFFÉRENTS avec des clés différentes : tous sont acceptés, un événement chacun (aucune fusion ni perte) ;
    c'est ensuite le plus récent par date serveur qui fait foi (tests de la chaîne de données). Le dernier onglet gagne : aucune fusion de paniers n'existe."""
    carts = [unique_cart() for _ in range(6)]
    try:
        with concurrent.futures.ThreadPoolExecutor(6) as pool:
            codes = [f.result().status_code for f in [pool.submit(post, tokens["customer"], body) for body, _ in carts]]
        assert codes == [202] * 6, codes
        written = [events(su, units) for _, units in carts]
        assert all(len(w) == 1 for w in written), "un événement par signal"
        assert len({w[0]["customer_id"] for w in written}) == 1
    finally:
        empty_the_cart(tokens)

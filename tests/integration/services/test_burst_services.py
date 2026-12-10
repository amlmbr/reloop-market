"""Envois SIMULTANÉS des écritures des commandes, du stock et de la connexion (pile réelle) : un seul effet, jamais d'erreur 5xx."""
import sys
import uuid
from pathlib import Path

import httpx
from conftest import INVENTORY, ORDERS, PAYMENT as PAYMENT_URL, auth
from test_auth_service import BASE, CLIENT, REDIRECT, _code_from_login_page
from test_orders_service import make_product, order  # noqa: F401  (fixture réutilisée)
from test_stock_service import get, k, post, reserve, stock_of

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from burst import burst, first_ok  # noqa: E402


def _history(tokens, unit_id):
    return [h["event_type"] for h in get(tokens["service_account"], f"/v1/inventory/units/{unit_id}").json()["history"]]


def test_the_same_customer_sent_at_once_is_created_once(tokens):
    body = {"company_name": "Atelier simultané", "email": f"burst-{uuid.uuid4().hex[:10]}@reloop.example", "city": "Lyon"}
    _, codes = burst(lambda: httpx.post(f"{ORDERS}/v1/customers", json=body, headers=auth(tokens["sales"]), timeout=30))
    assert codes == [201] + [409] * 5


def test_order_transitions_sent_at_once_move_the_order_and_the_stock_once(tokens, make_product, su):
    pid = make_product(stock=5)
    oid = order(tokens["customer"], [(pid, 2)]).json()["id"]
    for target in ("PREPARING", "SHIPPED", "DELIVERED"):
        answers, codes = burst(lambda: httpx.post(f"{ORDERS}/v1/orders/{oid}/transitions", json={"to": target}, headers=auth(tokens["logistics"]), timeout=60))
        assert set(codes) <= {200, 409} and first_ok(answers).json()["status"] == target, codes
        with su.cursor() as cur:
            cur.execute("SELECT count(*) FROM orders.order_status_history WHERE order_id = %s AND to_status = %s", (oid, target))
            assert cur.fetchone()[0] == 1, target
    after = stock_of(tokens["analyst"], pid)
    assert (after["quantity_on_hand"], after["quantity_reserved"]) == (3, 0), "consommé une seule fois"


def test_cancellations_sent_at_once_refund_and_release_once(tokens, make_product, su):
    from test_delivery import cancel, events, paid_order, payment_of, wait_cancelled

    pid, oid = paid_order(tokens, make_product, quantity=2, stock=5)
    answers, codes = burst(lambda: cancel(tokens["customer"], oid, "CHANGED_MIND"))
    assert set(codes) <= {200, 409} and first_ok(answers).json()["status"] in ("CANCELLING", "CANCELLED"), codes
    wait_cancelled(tokens, oid)
    assert payment_of(tokens, oid)["status"] == "REFUNDED"
    after = stock_of(tokens["analyst"], pid)
    assert (after["quantity_on_hand"], after["quantity_reserved"]) == (5, 0), "stock rendu une seule fois"
    assert events(su, "orders", "order.cancelled", oid) == 1 and events(su, "payments", "payment.refunded", payment_of(tokens, oid)["id"]) == 1

    _, other = paid_order(tokens, make_product)
    payment_id = payment_of(tokens, other)["id"]
    headers = {**auth(tokens["service_account"]), "Idempotency-Key": "burst-refund-" + uuid.uuid4().hex}
    answers, codes = burst(lambda: httpx.post(f"{PAYMENT_URL}/v1/payments/{payment_id}/refund", json={"reason": "ORDER_CANCELLED"}, headers=headers, timeout=60))
    assert set(codes) <= {200, 409} and first_ok(answers).json()["status"] == "REFUNDED", codes
    assert events(su, "payments", "payment.refunded", payment_id) == 1


def test_a_stock_receipt_confirmation_and_consumption_sent_at_once_count_once(tokens, make_product):
    pid, key, sa = make_product(stock=0), k(), tokens["service_account"]
    answers, codes = burst(lambda: post(sa, "/v1/inventory", {"product_id": pid, "warehouse_id": 3, "quantity": 6}, key))
    assert first_ok(answers) and set(codes) <= {200, 201, 409}, codes
    assert stock_of(tokens["analyst"], pid)["quantity_on_hand"] == 6

    rid = reserve(tokens, 900_500_000 + uuid.uuid4().int % 400_000, [(pid, 2)]).json()["id"]
    for step, status in (("confirm", "CONFIRMED"), ("consume", "CONSUMED")):
        answers, codes = burst(lambda: post(sa, f"/v1/inventory/reservations/{rid}/{step}"))
        assert set(codes) <= {200, 409} and first_ok(answers).json()["status"] == status, (step, codes)
    after = stock_of(tokens["analyst"], pid)
    assert (after["quantity_on_hand"], after["quantity_reserved"]) == (4, 0)


def test_unit_reception_check_reservation_release_and_installation_sent_at_once_count_once(tokens, make_product):
    pid, sa, logistics = make_product(stock=0), tokens["service_account"], tokens["logistics"]
    body = {"product_id": pid, "warehouse_id": 3, "serial_number": f"SN-BU-{uuid.uuid4().hex[:10].upper()}", "origin": "simultané"}
    answers, codes = burst(lambda: post(logistics, "/v1/inventory/units", body))
    assert codes == [201] + [409] * 5, codes
    unit_id = first_ok(answers).json()["id"]
    url = f"/v1/inventory/units/{unit_id}"

    key, check = k(), {"check_type": "FUNCTIONAL", "result": "PASS", "grade": "A"}
    received = len(_history(tokens, unit_id))
    answers, codes = burst(lambda: post(logistics, f"{url}/quality-checks", check, key))
    assert first_ok(answers) and set(codes) <= {200, 201, 409}, codes
    checked = len(_history(tokens, unit_id))
    assert stock_of(tokens["analyst"], pid)["quantity_on_hand"] == 1, "un seul exemplaire certifié"
    assert checked > received

    repair, key = str(uuid.uuid4()), k()
    answers, codes = burst(lambda: post(sa, f"{url}/reserve", {"repair_id": repair}, key))
    assert first_ok(answers) and set(codes) <= {200, 201, 409}, codes
    assert len(_history(tokens, unit_id)) == checked + 1
    assert stock_of(tokens["analyst"], pid)["quantity_reserved"] == 1

    answers, codes = burst(lambda: post(sa, f"{url}/release", {"reason": "simultané"}))
    assert first_ok(answers) and set(codes) <= {200, 409}, codes
    assert len(_history(tokens, unit_id)) == checked + 2, "UNE libération"
    assert stock_of(tokens["analyst"], pid)["quantity_reserved"] == 0

    assert post(sa, f"{url}/reserve", {"repair_id": repair}, k()).status_code in (200, 201)
    install = {"repair_id": repair, "installed_on": "Machine simultanée"}
    answers, codes = burst(lambda: httpx.post(f"{INVENTORY}{url}/install", json=install, headers=auth(logistics), timeout=60))
    assert first_ok(answers) and set(codes) <= {200, 409}, codes
    assert len(_history(tokens, unit_id)) == checked + 4, "une seconde réservation et UNE installation"
    after = stock_of(tokens["analyst"], pid)
    assert (after["quantity_on_hand"], after["quantity_reserved"]) == (0, 0)


def test_a_code_a_refresh_token_and_a_logout_sent_at_once_are_used_once():
    code, verifier = _code_from_login_page("analyst.demo")
    body = {"client_id": CLIENT, "code": code, "code_verifier": verifier, "redirect_uri": REDIRECT}
    _, codes = burst(lambda: httpx.post(f"{BASE}/token", json=body, timeout=30))
    assert codes == [200] + [400] * 5, codes

    code, verifier = _code_from_login_page("analyst.demo")
    tokens = httpx.post(f"{BASE}/token", json=body | {"code": code, "code_verifier": verifier}, timeout=30).json()
    renew = {"client_id": CLIENT, "refresh_token": tokens["refresh_token"]}
    answers, codes = burst(lambda: httpx.post(f"{BASE}/refresh", json=renew, timeout=30))
    assert codes.count(200) <= 1 and set(codes) <= {200, 400}, codes

    code, verifier = _code_from_login_page("analyst.demo")
    session = httpx.post(f"{BASE}/token", json=body | {"code": code, "code_verifier": verifier}, timeout=30).json()
    out = {"client_id": CLIENT, "refresh_token": session["refresh_token"]}
    _, codes = burst(lambda: httpx.post(f"{BASE}/logout", json=out, timeout=30))
    assert codes == [204] * 6, codes
    assert httpx.post(f"{BASE}/refresh", json=out, timeout=30).status_code == 400


# ---- livraison (ADR-031) : chaque action envoyée au même instant n'a qu'un seul effet ----------------------------------------------------------------
def _delivery_events(su, did, event_type):
    with su.cursor() as cur:
        cur.execute("SELECT count(*) FROM orders.shipment_events WHERE shipment_id = %s AND event_type = %s", (did, event_type))
        return cur.fetchone()[0]


def test_the_same_courier_identity_created_at_once_makes_one_profile(tokens):
    body = {"display_name": "TST-COURIER-" + uuid.uuid4().hex[:8], "zones": ["75"], "capacity": 2, "identity_subject": "burst-" + uuid.uuid4().hex}
    answers, codes = burst(lambda: httpx.post(f"{ORDERS}/v1/couriers", json=body, headers=auth(tokens["admin"]), timeout=30))
    assert codes.count(200) == 1 and set(codes) <= {200, 409}, codes


def test_two_couriers_assigned_at_once_only_one_assignment_wins(tokens, make_product, su):
    from test_deliveries import act, ready_delivery

    _, _, did = ready_delivery(tokens, make_product)
    counter = iter(range(1000))

    def attempt():
        return act(tokens, "logistics", did, "assign", {"courier_id": 1 if next(counter) % 2 == 0 else 2, "reason": "course"})

    answers, codes = burst(attempt)
    assert codes.count(200) >= 1 and set(codes) <= {200, 409}, codes
    assert _delivery_events(su, did, "ASSIGNED") == 1, "une seule affectation enregistrée, jamais deux livreurs pour la même livraison"
    with su.cursor() as cur:
        cur.execute("SELECT count(*) FROM orders.shipments WHERE id = %s AND status = 'ASSIGNED' AND courier_id IS NOT NULL", (did,))
        assert cur.fetchone()[0] == 1


def test_delivery_actions_sent_at_once_act_once(tokens, make_product, su):
    from test_deliveries import act, assigned_delivery, ready_delivery
    from test_delivery import paid_order, transition

    # ready
    pid, oid = paid_order(tokens, make_product)
    transition(tokens, oid, "PREPARING")
    from test_deliveries import delivery_id
    did = delivery_id(tokens, oid)
    answers, codes = burst(lambda: act(tokens, "logistics", did, "ready"))
    assert set(codes) <= {200, 409} and _delivery_events(su, did, "READY") == 1, codes
    # assign, reassign, unassign
    answers, codes = burst(lambda: act(tokens, "logistics", did, "assign", {"courier_id": 1, "reason": "course"}))
    assert set(codes) <= {200, 409} and _delivery_events(su, did, "ASSIGNED") == 1, codes
    answers, codes = burst(lambda: act(tokens, "logistics", did, "reassign", {"courier_id": 2, "reason": "course"}))
    assert set(codes) <= {200, 409} and _delivery_events(su, did, "REASSIGNED") == 1, codes
    answers, codes = burst(lambda: act(tokens, "logistics", did, "unassign", {"reason": "course"}))
    assert set(codes) <= {200, 409} and _delivery_events(su, did, "UNASSIGNED") == 1, codes
    assert act(tokens, "logistics", did, "assign", {"courier_id": 1, "reason": "reprise"}).status_code == 200
    # pickup : le stock n'est consommé qu'une fois
    answers, codes = burst(lambda: act(tokens, "courier", did, "pickup"))
    assert set(codes) <= {200, 409} and _delivery_events(su, did, "PICKED_UP") == 1, codes
    after = stock_of(tokens["analyst"], pid)
    assert (after["quantity_on_hand"], after["quantity_reserved"]) == (3, 0), "consommé une seule fois"
    # start, incident, retry, confirm
    answers, codes = burst(lambda: act(tokens, "courier", did, "start"))
    assert set(codes) <= {200, 409} and _delivery_events(su, did, "IN_DELIVERY") == 1, codes
    answers, codes = burst(lambda: act(tokens, "courier", did, "incident", {"kind": "CUSTOMER_ABSENT"}))
    assert set(codes) <= {200, 409} and _delivery_events(su, did, "FAILED_ATTEMPT") == 1, codes
    with su.cursor() as cur:
        cur.execute("SELECT attempts FROM orders.shipments WHERE id = %s", (did,))
        assert cur.fetchone()[0] == 1, "une seule tentative comptée"
    assert act(tokens, "courier", did, "start").status_code == 200
    answers, codes = burst(lambda: act(tokens, "courier", did, "confirm", {"received_by": "Accueil"}))
    assert set(codes) <= {200, 409} and _delivery_events(su, did, "DELIVERED") == 1, codes
    # retour : une autre livraison menée jusqu'au retour
    _, oid2, did2 = assigned_delivery(tokens, make_product)
    assert act(tokens, "courier", did2, "pickup").status_code == 200
    answers, codes = burst(lambda: act(tokens, "logistics", did2, "return", {"reason": "client injoignable"}))
    assert set(codes) <= {200, 409} and _delivery_events(su, did2, "RETURN_STARTED") == 1, codes
    answers, codes = burst(lambda: act(tokens, "logistics", did2, "return/receive", {"qc": "OK"}))
    assert set(codes) <= {200, 409} and _delivery_events(su, did2, "RETURNED") == 1, codes

"""orders-service de bout en bout (Saga) : catalogue GraphQL + inventory + payment + Keycloak + PostgreSQL, tous RÉELS.
Prouve : parcours payé, refus + compensation, stock refusé, idempotence, timeout ≠ refus, reprise après panne et redémarrage,
circuit breaker, séparation client A / client B, produit archivé, droits par rôle."""
import itertools
import subprocess
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx
import pytest

from conftest import CATALOG, INVENTORY, ORDERS, PAYMENT, auth, q
from common import pg_connect
from run_guard import new_sku  # noqa: E402  (SKU marqué par l'identité de l'exécution : voir tests/run_guard.py)

ROOT = Path(__file__).resolve().parents[3]
_n = itertools.count(1)
PUMP = {"voltage": 230, "flow_rate": 150, "pressure": 15, "dimensions": {"length_mm": 100}}


def k() -> str:
    return "ord-" + uuid.uuid4().hex


def gql(tok, query, variables=None):
    r = httpx.post(CATALOG, json={"query": query, "variables": variables or {}}, headers=auth(tok), timeout=20)
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture()
def make_product(tokens):
    def make(stock=10, price=5000, publish=True):
        sku = new_sku("T")
        d = gql(tokens["catalog_manager"], "mutation($i: CreateProductInput!){ createProduct(input:$i){ productId version } }",
                {"i": {"sku": sku, "name": "Pièce de test", "category": "PUMP", "priceCents": price, "attributes": PUMP, "publish": publish}})
        pid = d["data"]["createProduct"]["productId"]
        if stock:
            r = httpx.post(f"{INVENTORY}/v1/inventory", json={"product_id": pid, "warehouse_id": 3, "quantity": stock},
                           headers={**auth(tokens["service_account"]), "Idempotency-Key": k()}, timeout=20)
            assert r.status_code == 201, r.text
        return pid
    return make


def order(tok, items, key=None, simulate=None, customer_id=None, timeout=30):
    h = {**auth(tok), "Idempotency-Key": key or k()}
    if simulate:
        h["X-Simulate-Payment"] = simulate
    body = {"items": [{"product_id": p, "quantity": n} for p, n in items]}
    if customer_id is not None:
        body["customer_id"] = customer_id
    return httpx.post(f"{ORDERS}/v1/orders", json=body, headers=h, timeout=timeout)


def get_order(tok, oid):
    return httpx.get(f"{ORDERS}/v1/orders/{oid}", headers=auth(tok), timeout=20)


def wait_status(tok, oid, statuses, timeout=40):
    deadline, last = time.time() + timeout, None
    while time.time() < deadline:
        last = get_order(tok, oid).json()
        if last["status"] in statuses:
            return last
        time.sleep(1.5)
    raise AssertionError(f"commande {oid} : statut {last['status']} / saga {last.get('saga')} au lieu de {statuses}")


def stock(tokens, pid):
    return httpx.get(f"{INVENTORY}/v1/inventory", params={"product_id": pid}, headers=auth(tokens["analyst"]), timeout=20).json()["items"][0]


def compose(*args):
    return subprocess.run(["docker", "compose", "--profile", "core", *args], cwd=ROOT, capture_output=True, text=True, timeout=240)


def wait_healthy(service, port, timeout=90):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            if httpx.get(f"http://127.0.0.1:{port}/actuator/health/readiness", timeout=2).status_code == 200:
                return
        except httpx.HTTPError:
            pass
        time.sleep(2)
    raise AssertionError(f"{service} ne répond plus")


# ---- authentification et droits ---------------------------------------------------------------------------------------
def test_401_and_403(tokens, make_product):
    pid = make_product()
    assert httpx.post(f"{ORDERS}/v1/orders", json={"items": []}, timeout=10).status_code == 401
    assert httpx.get(f"{ORDERS}/v1/orders", headers=auth("pas-un-jeton"), timeout=10).status_code == 401
    assert httpx.get(f"{ORDERS}/v1/orders", headers=auth(tokens["id_token"]), timeout=10).status_code == 401
    for role in ("analyst", "logistics", "catalog_manager", "service_account"):
        r = order(tokens[role], [(pid, 1)])
        assert r.status_code == 403 and r.json()["code"] == "FORBIDDEN", role
    assert httpx.get(f"{ORDERS}/v1/customers", headers=auth(tokens["customer"]), timeout=10).status_code == 403
    assert httpx.get(f"{ORDERS}/v1/diagnostics", headers=auth(tokens["analyst"]), timeout=10).status_code == 403
    assert httpx.get(f"{ORDERS}/v1/diagnostics", headers=auth(tokens["admin"]), timeout=10).status_code == 200


# ---- parcours nominal ---------------------------------------------------------------------------------------------
def test_customer_order_is_paid_with_server_side_total_and_consistent_everywhere(tokens, make_product, su):
    pid = make_product(stock=10, price=5000)
    h = {**auth(tokens["customer"]), "Idempotency-Key": k()}
    body = {"items": [{"product_id": pid, "quantity": 3}], "total_cents": 1, "unit_price_cents": 1}  # prix/total du client : ignorés
    r = httpx.post(f"{ORDERS}/v1/orders", json=body, headers=h, timeout=30)
    assert r.status_code == 201, r.text
    o = r.json()
    assert o["status"] == "PAID" and o["total_cents"] == 15000 and o["customer_id"] == 1
    d = get_order(tokens["customer"], o["id"]).json()
    assert [(i["product_id"], i["quantity"], i["unit_price_cents"], i["line_total_cents"]) for i in d["items"]] == [(pid, 3, 5000, 15000)]
    assert [(x["from_status"], x["to_status"]) for x in d["history"]] == [
        (None, "PENDING"), ("PENDING", "STOCK_RESERVED"), ("STOCK_RESERVED", "PAYMENT_PENDING"), ("PAYMENT_PENDING", "PAID")]
    assert d["saga"]["state"] == "COMPLETED" and d["saga"]["next_action"] is None and "RESERVATION_CONFIRMED" in d["saga"]["steps"]
    s = stock(tokens, pid)
    assert (s["quantity_on_hand"], s["quantity_reserved"], s["quantity_available"]) == (10, 3, 7)
    assert q(su, "SELECT status FROM inventory.reservations WHERE order_id = %s", (o["id"],)) == [("CONFIRMED",)]
    assert q(su, "SELECT status, amount_cents FROM payments.payments WHERE order_id = %s", (o["id"],)) == [("SUCCEEDED", 15000)]
    assert [r[0] for r in q(su, "SELECT event_type FROM orders.outbox_events WHERE (payload->>'order_id')::bigint = %s", (o["id"],))] == ["order.created"]
    assert q(su, "SELECT count(*) FROM inventory.outbox_events WHERE event_type='reservation.created' AND (payload->>'order_id')::bigint = %s", (o["id"],))[0][0] == 1
    assert q(su, "SELECT count(*) FROM payments.outbox_events WHERE event_type='payment.succeeded' AND (payload->>'order_id')::bigint = %s", (o["id"],))[0][0] == 1
    assert "email" not in str(q(su, "SELECT payload FROM orders.outbox_events WHERE (payload->>'order_id')::bigint = %s", (o["id"],))).lower()


def test_logistics_flow_ships_and_consumes_stock_once(tokens, make_product):
    pid = make_product(stock=5)
    oid = order(tokens["customer"], [(pid, 2)]).json()["id"]
    t = lambda role, to: httpx.post(f"{ORDERS}/v1/orders/{oid}/transitions", json={"to": to}, headers=auth(tokens[role]), timeout=30)
    assert t("analyst", "PREPARING").status_code == 403
    assert t("logistics", "SHIPPED").status_code == 409, "on n'expédie pas une commande non préparée"
    assert t("logistics", "PREPARING").json()["status"] == "PREPARING"
    assert t("logistics", "PREPARING").status_code == 200, "rejeu idempotent"
    assert t("logistics", "SHIPPED").json()["status"] == "SHIPPED"
    assert t("logistics", "SHIPPED").status_code == 200
    s = stock(tokens, pid)
    assert (s["quantity_on_hand"], s["quantity_reserved"]) == (3, 0), "consommé une seule fois"
    assert t("logistics", "DELIVERED").json()["status"] == "DELIVERED"


# ---- refus de paiement et compensation ---------------------------------------------------------------------------------------
def test_declined_payment_releases_the_reservation_and_marks_payment_failed(tokens, make_product, su):
    pid = make_product(stock=4)
    o = order(tokens["customer"], [(pid, 2)], simulate="decline").json()
    assert o["status"] == "PAYMENT_FAILED"
    d = get_order(tokens["customer"], o["id"]).json()
    assert [(x["from_status"], x["to_status"]) for x in d["history"]][-3:] == [
        ("STOCK_RESERVED", "PAYMENT_PENDING"), ("PAYMENT_PENDING", "COMPENSATION_PENDING"), ("COMPENSATION_PENDING", "PAYMENT_FAILED")]
    assert d["saga"]["state"] == "COMPENSATED" and "STOCK_RELEASED" in d["saga"]["steps"]
    s = stock(tokens, pid)
    assert (s["quantity_reserved"], s["quantity_available"]) == (0, 4), "stock rendu"
    assert q(su, "SELECT status FROM inventory.reservations WHERE order_id = %s", (o["id"],)) == [("RELEASED",)]
    assert q(su, "SELECT status FROM payments.payments WHERE order_id = %s", (o["id"],)) == [("DECLINED",)]


def test_amount_above_the_simulated_limit_is_declined_without_any_simulation_header(tokens, make_product):
    pid = make_product(stock=2, price=2_100_000)
    assert order(tokens["customer"], [(pid, 1)]).json()["status"] == "PAYMENT_FAILED"
    assert stock(tokens, pid)["quantity_reserved"] == 0


def test_insufficient_stock_cancels_the_order_without_reservation_or_payment(tokens, make_product, su):
    pid = make_product(stock=2)
    o = order(tokens["customer"], [(pid, 5)]).json()
    assert o["status"] == "CANCELLED"
    d = get_order(tokens["customer"], o["id"]).json()
    assert d["saga"]["state"] == "FAILED" and "STOCK_RESERVE_REFUSED" in d["saga"]["steps"]
    assert stock(tokens, pid)["quantity_reserved"] == 0
    assert q(su, "SELECT count(*) FROM payments.payments WHERE order_id = %s", (o["id"],))[0][0] == 0


def test_last_piece_two_concurrent_orders_only_one_wins(tokens, make_product):
    pid = make_product(stock=1)
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda tok: order(tokens[tok], [(pid, 1)]).json(), ["customer", "customer_b"]))
    assert sorted(r["status"] for r in results) == ["CANCELLED", "PAID"]
    s = stock(tokens, pid)
    assert (s["quantity_on_hand"], s["quantity_reserved"], s["quantity_available"]) == (1, 1, 0)


# ---- idempotence ----------------------------------------------------------------------------------------------------------------
def test_same_key_same_body_returns_the_same_order_and_does_not_reserve_twice(tokens, make_product, su):
    pid, key = make_product(stock=10), k()
    a = order(tokens["customer"], [(pid, 2)], key=key)
    b = order(tokens["customer"], [(pid, 2)], key=key)
    assert a.status_code == 201 and b.status_code == 200 and b.headers.get("idempotent-replay") == "true"
    assert a.json()["id"] == b.json()["id"]
    assert stock(tokens, pid)["quantity_reserved"] == 2
    assert q(su, "SELECT count(*) FROM orders.order_items WHERE product_id = %s", (pid,))[0][0] == 1


def test_same_key_different_body_is_a_conflict(tokens, make_product):
    pid, key = make_product(stock=10), k()
    assert order(tokens["customer"], [(pid, 1)], key=key).status_code == 201
    r = order(tokens["customer"], [(pid, 2)], key=key)
    assert r.status_code == 409 and r.json()["code"] == "IDEMPOTENCY_KEY_REUSED"
    assert stock(tokens, pid)["quantity_reserved"] == 1


def test_same_key_sent_concurrently_creates_a_single_order(tokens, make_product, su):
    """Répété 6 fois : le défaut de course (500 sur un état périmé) n'apparaissait que par intermittence."""
    for _ in range(6):
        pid, key = make_product(stock=10), k()
        with ThreadPoolExecutor(6) as pool:
            results = list(pool.map(lambda _: order(tokens["customer"], [(pid, 1)], key=key), range(6)))
        statuses = sorted(r.status_code for r in results)
        assert all(s in (200, 201, 409) for s in statuses), [(r.status_code, r.text[:120]) for r in results]
        ids = {r.json()["id"] for r in results if r.status_code in (200, 201)}
        assert len(ids) == 1 and 201 in statuses
        assert q(su, "SELECT count(*) FROM orders.order_items WHERE product_id = %s", (pid,))[0][0] == 1
        assert stock(tokens, pid)["quantity_reserved"] == 1
        assert {r.json()["code"] for r in results if r.status_code == 409} <= {"REQUEST_IN_PROGRESS"}


# ---- produit : archivé, brouillon, inconnu -------------------------------------------------------------------------------------
def test_archived_draft_and_unknown_products_are_refused_and_history_is_kept(tokens, make_product, su):
    pid = make_product(stock=5)
    done = order(tokens["customer"], [(pid, 1)]).json()
    assert done["status"] == "PAID"
    d = gql(tokens["catalog_manager"], "mutation($i:Int!){ archiveProduct(productId:$i, expectedVersion:1){ status } }", {"i": pid})
    assert d["data"]["archiveProduct"]["status"] == "INACTIVE"
    key = k()
    r = order(tokens["customer"], [(pid, 1)], key=key)
    assert r.status_code == 422 and r.json()["code"] == "PRODUCT_UNAVAILABLE"
    kept = get_order(tokens["customer"], done["id"]).json()
    assert kept["status"] == "PAID" and kept["items"][0]["product_id"] == pid, "l'historique de la commande est conservé"
    draft = make_product(stock=0, publish=False)
    assert order(tokens["customer"], [(draft, 1)]).json()["code"] == "PRODUCT_UNAVAILABLE"
    assert order(tokens["customer"], [(987654321, 1)]).json()["code"] == "PRODUCT_NOT_FOUND"
    assert q(su, "SELECT count(*) FROM orders.order_items WHERE product_id = ANY(%s)", ([draft, 987654321],))[0][0] == 0
    # un échec de validation n'enferme pas la clé : après correction, la même clé est réutilisable
    ok_pid = make_product(stock=3)
    assert order(tokens["customer"], [(ok_pid, 1)], key=key).status_code == 201


def test_validation_errors(tokens, make_product):
    pid = make_product()
    for body in ({"items": []}, {"items": [{"product_id": pid, "quantity": 0}]}, {"items": [{"product_id": pid, "quantity": 1}, {"product_id": pid, "quantity": 2}]}):
        r = httpx.post(f"{ORDERS}/v1/orders", json=body, headers={**auth(tokens["customer"]), "Idempotency-Key": k()}, timeout=20)
        assert r.status_code == 422, body
    r = httpx.post(f"{ORDERS}/v1/orders", json={"items": [{"product_id": pid, "quantity": 1}]}, headers=auth(tokens["customer"]), timeout=20)
    assert r.status_code == 422, "Idempotency-Key obligatoire"


# ---- isolation des clients ---------------------------------------------------------------------------------------------------------
def test_customer_cannot_read_or_list_another_customers_orders(tokens, make_product):
    pid = make_product(stock=10)
    a = order(tokens["customer"], [(pid, 1)]).json()
    b = order(tokens["customer_b"], [(pid, 1)]).json()
    assert a["customer_id"] == 1 and b["customer_id"] == 2
    assert get_order(tokens["customer_b"], a["id"]).status_code == 404, "la commande d'un autre client est introuvable"
    assert get_order(tokens["customer"], b["id"]).status_code == 404
    assert get_order(tokens["customer"], a["id"]).status_code == 200
    mine = httpx.get(f"{ORDERS}/v1/orders", params={"page_size": 100}, headers=auth(tokens["customer"]), timeout=20).json()
    assert mine["items"] and {o["customer_id"] for o in mine["items"]} == {1}
    allo = httpx.get(f"{ORDERS}/v1/orders", params={"page_size": 100}, headers=auth(tokens["analyst"]), timeout=20).json()
    assert {1, 2} <= {o["customer_id"] for o in allo["items"]}
    assert get_order(tokens["analyst"], a["id"]).status_code == 200 and get_order(tokens["analyst"], b["id"]).status_code == 200


def test_customer_cannot_order_for_someone_else(tokens, make_product):
    pid = make_product()
    r = order(tokens["customer"], [(pid, 1)], customer_id=2)
    assert r.status_code == 403 and r.json()["code"] == "FORBIDDEN"
    assert order(tokens["customer"], [(pid, 1)], customer_id=1).status_code == 201, "son propre identifiant reste accepté"


def test_staff_orders_for_a_customer_and_must_name_one(tokens, make_product):
    pid = make_product(stock=10)
    assert order(tokens["sales"], [(pid, 1)]).status_code == 422
    r = order(tokens["sales"], [(pid, 1)], customer_id=5)
    assert r.status_code == 201 and r.json()["customer_id"] == 5
    assert order(tokens["admin"], [(pid, 1)], customer_id=999999).json()["code"] == "CUSTOMER_NOT_FOUND"


def test_list_filters_sort_and_pagination(tokens, make_product):
    pid = make_product(stock=20)
    for n in (1, 2, 3):
        order(tokens["customer"], [(pid, n)])
    page = httpx.get(f"{ORDERS}/v1/orders", params={"status": "PAID", "sort": "total_asc", "page_size": 100}, headers=auth(tokens["analyst"]), timeout=20).json()
    totals = [o["total_cents"] for o in page["items"]]
    assert page["total"] >= 3 and totals == sorted(totals) and all(o["status"] == "PAID" for o in page["items"])
    assert httpx.get(f"{ORDERS}/v1/orders", params={"page_size": 101}, headers=auth(tokens["analyst"]), timeout=20).status_code == 422
    assert httpx.get(f"{ORDERS}/v1/orders", params={"sort": "bizarre"}, headers=auth(tokens["analyst"]), timeout=20).status_code == 422


def test_customers_api(tokens):
    email = f"test-{uuid.uuid4().hex[:8]}@reloop.example"
    body = {"company_name": "Atelier de test", "email": email.upper(), "city": "Lyon"}
    h = lambda role: auth(tokens[role])
    r = httpx.post(f"{ORDERS}/v1/customers", json=body, headers=h("sales"), timeout=20)
    assert r.status_code == 201 and r.json()["email"] == email and r.json()["linked_account"] is False
    assert httpx.post(f"{ORDERS}/v1/customers", json=body, headers=h("admin"), timeout=20).json()["code"] == "CUSTOMER_EXISTS"
    assert httpx.post(f"{ORDERS}/v1/customers", json=body, headers=h("analyst"), timeout=20).status_code == 403
    assert httpx.post(f"{ORDERS}/v1/customers", json={"company_name": "", "email": "pas-un-email"}, headers=h("admin"), timeout=20).status_code == 422
    found = httpx.get(f"{ORDERS}/v1/customers", params={"q": "atelier de test"}, headers=h("analyst"), timeout=20).json()
    assert found["total"] >= 1


# ---- résultat de paiement inconnu : jamais un refus ------------------------------------------------------------------------------
def test_unknown_payment_result_is_reconciled_not_refused(tokens, make_product, su):
    pid = make_product(stock=3)
    o = order(tokens["customer"], [(pid, 1)], simulate="unknown").json()
    assert o["status"] == "PAYMENT_PENDING", "résultat inconnu : la commande n'est ni payée ni refusée"
    d = get_order(tokens["customer"], o["id"]).json()
    assert d["saga"]["state"] == "PAYMENT_UNKNOWN" and d["saga"]["next_action"] == "RECONCILE_PAYMENT"
    assert stock(tokens, pid)["quantity_reserved"] == 1, "le stock reste réservé pendant l'incertitude"
    paid = wait_status(tokens["customer"], o["id"], {"PAID"})
    assert paid["saga"]["state"] == "COMPLETED"
    assert q(su, "SELECT a.attempt_no, a.status FROM payments.payment_attempts a JOIN payments.payments p ON p.id=a.payment_id WHERE p.order_id=%s", (o["id"],)) == [(1, "SUCCEEDED")]


def test_payment_timeout_is_reconciled_without_double_payment(tokens, make_product, su):
    """La réponse du paiement dépasse le timeout d'orders-service (2 s) alors que le paiement est validé côté payment-service."""
    pid = make_product(stock=3)
    o = order(tokens["customer"], [(pid, 1)], simulate="slow-success").json()
    assert o["status"] == "PAYMENT_PENDING", "timeout ≠ refus"
    paid = wait_status(tokens["customer"], o["id"], {"PAID"})
    assert paid["status"] == "PAID"
    assert q(su, "SELECT count(*), count(*) FILTER (WHERE a.status='SUCCEEDED') FROM payments.payment_attempts a JOIN payments.payments p ON p.id=a.payment_id WHERE p.order_id=%s", (o["id"],)) == [(1, 1)]
    assert q(su, "SELECT count(*) FROM payments.outbox_events WHERE event_type='payment.succeeded' AND (payload->>'order_id')::bigint=%s", (o["id"],))[0][0] == 1


# ---- panne, circuit breaker, reprise après redémarrage ------------------------------------------------------------------------------
def test_inventory_outage_opens_the_circuit_then_saga_resumes_after_restart_of_orders(tokens, make_product):
    pid = make_product(stock=10)  # assez pour les 6 commandes mises en attente pendant la panne
    stopped_inventory = False
    try:
        assert compose("stop", "stock-service").returncode == 0
        stopped_inventory = True
        first = order(tokens["customer"], [(pid, 1)]).json()
        assert first["status"] == "PENDING", "stock injoignable : pas de refus, la saga attend"
        d = get_order(tokens["customer"], first["id"]).json()
        assert d["saga"]["state"] == "STOCK_RESERVING" and d["saga"]["next_action"] == "RETRY_RESERVE" and d["saga"]["last_error"]
        for _ in range(4):  # quelques échecs techniques de plus : le circuit s'ouvre
            order(tokens["customer"], [(pid, 1)])
        circuits = httpx.get(f"{ORDERS}/v1/diagnostics", headers=auth(tokens["admin"]), timeout=20).json()["circuits"]
        assert circuits["inventory"] == "OPEN", circuits
        t0 = time.time()
        order(tokens["customer"], [(pid, 1)])
        assert time.time() - t0 < 1.5, "circuit ouvert : échec immédiat, sans attendre les timeouts"
        # redémarrage d'orders-service PENDANT la panne : l'état de la saga est persistant
        assert compose("restart", "orders-service").returncode == 0
        wait_healthy("orders-service", 8001)
        assert compose("start", "stock-service").returncode == 0
        stopped_inventory = False
        wait_healthy("stock-service", 8002)
        done = wait_status(tokens["customer"], first["id"], {"PAID"}, timeout=90)
        assert done["saga"]["state"] == "COMPLETED"
        assert httpx.get(f"{ORDERS}/v1/diagnostics", headers=auth(tokens["admin"]), timeout=20).json()["circuits"]["inventory"] in ("CLOSED", "HALF_OPEN")
    finally:
        if stopped_inventory:
            compose("start", "stock-service")
            wait_healthy("stock-service", 8002)


def test_interrupted_compensation_stays_visible_and_is_replayed(tokens, make_product, su):
    """Compensation (libération du stock) en échec : l'état reste visible et rejouable, puis la reprise aboutit."""
    pid = make_product(stock=4)
    held = order(tokens["customer"], [(pid, 2)], simulate="unknown").json()  # réservation active, paiement en attente
    oid = held["id"]
    # On interrompt la réconciliation pour simuler un échec de paiement confirmé suivi d'une panne du stock.
    with pg_connect("orders_owner") as c:
        q(c, "UPDATE saga_instances SET state='COMPENSATING', steps_completed = steps_completed || '[\"PAYMENT_DECLINED\"]'::jsonb, "
             "next_action='RETRY_RELEASE', next_action_at = now() + interval '3 seconds' WHERE order_id = %s", (oid,))
        q(c, "UPDATE orders SET status='COMPENSATION_PENDING' WHERE id = %s", (oid,))
        c.commit()
    restarted = False
    try:
        assert compose("stop", "stock-service").returncode == 0
        restarted = True
        deadline = time.time() + 40
        d = None
        while time.time() < deadline:
            d = get_order(tokens["customer"], oid).json()
            if d["saga"]["last_error"]:
                break
            time.sleep(2)
        assert d["status"] == "COMPENSATION_PENDING" and d["saga"]["state"] in ("COMPENSATING", "COMPENSATION_FAILED") and d["saga"]["last_error"], d
        assert d["saga"]["next_action"] == "RETRY_RELEASE", "échec visible ET rejouable"
        assert compose("start", "stock-service").returncode == 0
        restarted = False
        wait_healthy("stock-service", 8002)
        final = wait_status(tokens["customer"], oid, {"PAYMENT_FAILED"}, timeout=120)
        assert final["saga"]["state"] == "COMPENSATED"
        assert stock(tokens, pid)["quantity_reserved"] == 0, "stock libéré une seule fois"
    finally:
        if restarted:
            compose("start", "stock-service")
            wait_healthy("stock-service", 8002)


def test_database_audit_after_all_order_flows(su):
    """Audit transversal sur les données créées par les flux ci-dessus (la Saga a laissé un état cohérent)."""
    assert q(su, """SELECT count(*) FROM orders.orders o WHERE o.status IN ('PAID','PREPARING','SHIPPED','DELIVERED')
                    AND NOT EXISTS (SELECT 1 FROM payments.payments p WHERE p.order_id=o.id AND p.status='SUCCEEDED' AND p.amount_cents=o.total_cents)""") == [(0,)]
    assert q(su, """SELECT count(*) FROM orders.orders o JOIN inventory.reservations r ON r.order_id=o.id
                    WHERE o.status IN ('PAYMENT_FAILED','CANCELLED') AND r.status IN ('ACTIVE','CONFIRMED','CONSUMED')""") == [(0,)]
    assert q(su, "SELECT count(*) FROM orders.orders WHERE total_cents <> (SELECT sum(line_total_cents) FROM orders.order_items i WHERE i.order_id = orders.id)") == [(0,)]
    assert q(su, "SELECT count(*) FROM orders.saga_instances WHERE state='COMPLETED' AND next_action IS NOT NULL") == [(0,)]

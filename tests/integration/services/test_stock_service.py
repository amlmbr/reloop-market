"""stock-service (conteneur Java 21) : droits, idempotence, réservation atomique sous concurrence, compensation, expiration."""
import itertools
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest

from conftest import INVENTORY, auth, q
from common import pg_connect

_pid = itertools.count(990100)
_oid = itertools.count(900000100)
WH_BIG = 3  # MRS : grande capacité, de la place pour les réceptions de test


def k() -> str:
    return "t-" + uuid.uuid4().hex


def post(tok, path, body=None, key=None, **kw):
    h = {**auth(tok), **({"Idempotency-Key": key} if key else {})}
    return httpx.post(f"{INVENTORY}{path}", json=body, headers=h, timeout=20, **kw)


def get(tok, path, **params):
    return httpx.get(f"{INVENTORY}{path}", headers=auth(tok), params=params, timeout=20)


def stock_of(tok, pid, wid=WH_BIG):
    items = get(tok, "/v1/inventory", product_id=pid, warehouse_id=wid).json()["items"]
    return items[0] if items else None


def receive(tokens, pid, qty, wid=WH_BIG, key=None):
    r = post(tokens["service_account"], "/v1/inventory", {"product_id": pid, "warehouse_id": wid, "quantity": qty}, key or k())
    assert r.status_code == 201, r.text
    return r.json()


def reserve(tokens, order_id, items, key=None, tok="service_account"):
    return post(tokens[tok], "/v1/inventory/reservations", {"order_id": order_id, "items": [{"product_id": p, "quantity": n} for p, n in items]}, key or k())


# ---- 401 -----------------------------------------------------------------------------------------------------
def test_no_token_garbage_tampered_and_id_token_are_401(tokens):
    assert httpx.get(f"{INVENTORY}/v1/warehouses", timeout=10).status_code == 401
    assert get("pas-un-jeton", "/v1/warehouses").status_code == 401
    head, body, sig = tokens["admin"].split(".")
    assert get(f"{head}.{body}.{'A' if sig[0] != 'A' else 'B'}{sig[1:]}", "/v1/warehouses").status_code == 401
    assert get(tokens["id_token"], "/v1/warehouses").status_code == 401
    r = httpx.get(f"{INVENTORY}/v1/warehouses", timeout=10)
    assert r.headers["content-type"].startswith("application/problem+json") and r.json()["code"] == "UNAUTHENTICATED" and r.json()["correlation_id"]


def test_health_is_public_but_nothing_else_is(tokens):
    assert httpx.get(f"{INVENTORY}/actuator/health/liveness", timeout=10).status_code == 200
    assert httpx.get(f"{INVENTORY}/actuator/env", timeout=10).status_code in (401, 403, 404)


# ---- 403 : matrice de droits ----------------------------------------------------------------------------------
@pytest.mark.parametrize("role,expected", [("admin", 200), ("analyst", 200), ("logistics", 200), ("customer", 403), ("sales", 403),
                                           ("catalog_manager", 403), ("service_account", 403)])
def test_warehouses_rbac(tokens, role, expected):
    assert get(tokens[role], "/v1/warehouses").status_code == expected


@pytest.mark.parametrize("role,expected", [("admin", 200), ("catalog_manager", 200), ("analyst", 200), ("logistics", 200),
                                           ("service_account", 200), ("sales", 403), ("customer", 403)])
def test_stock_read_rbac(tokens, role, expected):
    assert get(tokens[role], "/v1/inventory").status_code == expected


@pytest.mark.parametrize("role", ["analyst", "logistics", "sales", "customer", "catalog_manager"])
def test_roles_without_right_cannot_reserve(tokens, role):
    r = reserve(tokens, next(_oid), [(1001, 1)], tok=role)
    assert r.status_code == 403 and r.json()["code"] == "FORBIDDEN"


@pytest.mark.parametrize("role", ["analyst", "sales", "customer", "catalog_manager"])
def test_roles_without_right_cannot_write_stock(tokens, role):
    assert post(tokens[role], "/v1/inventory", {"product_id": 990001, "warehouse_id": 3, "quantity": 1}, k()).status_code == 403


def test_logistics_can_receive_stock_but_not_reserve(tokens):
    pid = next(_pid)
    r = post(tokens["logistics"], "/v1/inventory", {"product_id": pid, "warehouse_id": WH_BIG, "quantity": 4}, k())
    assert r.status_code == 201 and r.json()["quantity_available"] == 4


# ---- lecture : cohérence avec la base ---------------------------------------------------------------------------
def test_warehouses_match_database_truth(tokens, su):
    api = {w["code"]: w for w in get(tokens["logistics"], "/v1/warehouses").json()}
    db = {r[0]: r for r in q(su, "SELECT code, used_units, reserved_units, status FROM inventory.warehouse_occupancy")}
    assert set(api) == set(db) and api["LIL"]["status"] == "SATURATION_PROCHE" and api["LIL"]["fill_rate_pct"] > 90
    for code, w in api.items():
        assert (w["used_units"], w["reserved_units"], w["status"]) == db[code][1:]


def test_stock_listing_filters_pagination_and_low_only(tokens):
    low = get(tokens["analyst"], "/v1/inventory", low_only="true", page_size=100).json()
    assert low["total"] >= 3 and all(i["is_low"] and i["quantity_available"] == i["quantity_on_hand"] - i["quantity_reserved"] for i in low["items"])
    p1 = get(tokens["analyst"], "/v1/inventory", page=1, page_size=5).json()
    p2 = get(tokens["analyst"], "/v1/inventory", page=2, page_size=5).json()
    assert len(p1["items"]) == 5 and not ({(i["product_id"], i["warehouse_id"]) for i in p1["items"]} & {(i["product_id"], i["warehouse_id"]) for i in p2["items"]})
    assert get(tokens["analyst"], "/v1/inventory", page_size=101).status_code == 422


# ---- réception ---------------------------------------------------------------------------------------------------
def test_receipt_is_idempotent_and_detects_key_reuse(tokens):
    pid, key = next(_pid), k()
    body = {"product_id": pid, "warehouse_id": WH_BIG, "quantity": 5}
    a = post(tokens["service_account"], "/v1/inventory", body, key)
    b = post(tokens["service_account"], "/v1/inventory", body, key)
    assert a.status_code == 201 and b.status_code == 200 and b.headers.get("idempotent-replay") == "true"
    assert stock_of(tokens["analyst"], pid)["quantity_on_hand"] == 5, "reçu une seule fois"
    c = post(tokens["service_account"], "/v1/inventory", {**body, "quantity": 6}, key)
    assert c.status_code == 409 and c.json()["code"] == "IDEMPOTENCY_KEY_REUSED"
    assert stock_of(tokens["analyst"], pid)["quantity_on_hand"] == 5


def test_receipt_beyond_capacity_and_unknown_warehouse_are_refused(tokens):
    r = post(tokens["service_account"], "/v1/inventory", {"product_id": next(_pid), "warehouse_id": 2, "quantity": 100000}, k())
    assert r.status_code == 409 and r.json()["code"] == "CAPACITY_EXCEEDED"
    r = post(tokens["service_account"], "/v1/inventory", {"product_id": next(_pid), "warehouse_id": 999, "quantity": 1}, k())
    assert r.status_code == 422 and r.json()["code"] == "UNKNOWN_WAREHOUSE"
    assert post(tokens["service_account"], "/v1/inventory", {"product_id": 1, "warehouse_id": 3, "quantity": 0}, k()).status_code == 422
    assert post(tokens["service_account"], "/v1/inventory", {"product_id": 1, "warehouse_id": 3, "quantity": 1}).status_code == 422, "Idempotency-Key obligatoire"


# ---- réservation -------------------------------------------------------------------------------------------------
def test_reservation_reserves_atomically_and_replay_changes_nothing(tokens, su):
    p1, p2, oid, key = next(_pid), next(_pid), next(_oid), k()
    receive(tokens, p1, 10)
    receive(tokens, p2, 10)
    r = reserve(tokens, oid, [(p1, 3), (p2, 2)], key)
    assert r.status_code == 201
    res = r.json()
    assert res["status"] == "ACTIVE" and res["expires_at"] and {(i["product_id"], i["quantity"]) for i in res["items"]} == {(p1, 3), (p2, 2)}
    assert (stock_of(tokens["analyst"], p1)["quantity_reserved"], stock_of(tokens["analyst"], p1)["quantity_available"]) == (3, 7)
    again = reserve(tokens, oid, [(p1, 3), (p2, 2)], key)
    assert again.status_code == 200 and again.json()["id"] == res["id"] and stock_of(tokens["analyst"], p1)["quantity_reserved"] == 3
    # mouvements et événements dans la même transaction que la réservation
    moves = q(su, "SELECT movement_type, reserved_delta FROM inventory.stock_movements WHERE reservation_id = %s ORDER BY product_id", (res["id"],))
    assert moves == [("RESERVE", 3), ("RESERVE", 2)]
    ev = {r[0] for r in q(su, "SELECT event_type FROM inventory.outbox_events WHERE aggregate_id = %s OR payload->>'reservation_id' = %s", (res["id"], res["id"]))}
    assert "reservation.created" in ev
    assert q(su, "SELECT count(*) FROM inventory.outbox_events WHERE event_type='stock.movement' AND (payload->>'product_id')::int IN (%s,%s) AND payload->>'movement_type'='RESERVE'", (p1, p2))[0][0] == 2


def test_multi_line_reservation_is_all_or_nothing(tokens):
    p1, p2 = next(_pid), next(_pid)
    receive(tokens, p1, 10)
    receive(tokens, p2, 1)
    r = reserve(tokens, next(_oid), [(p1, 5), (p2, 2)])
    assert r.status_code == 409 and r.json()["code"] == "INSUFFICIENT_STOCK"
    assert stock_of(tokens["analyst"], p1)["quantity_reserved"] == 0, "la première ligne n'est pas restée réservée"


def test_same_order_cannot_hold_two_live_reservations(tokens):
    pid, oid = next(_pid), next(_oid)
    receive(tokens, pid, 10)
    assert reserve(tokens, oid, [(pid, 1)]).status_code == 201
    r = reserve(tokens, oid, [(pid, 1)])
    assert r.status_code == 409 and r.json()["code"] == "RESERVATION_EXISTS"
    assert stock_of(tokens["analyst"], pid)["quantity_reserved"] == 1


def test_reservation_idempotency_key_reuse_with_other_body_is_a_conflict(tokens):
    pid, oid, key = next(_pid), next(_oid), k()
    receive(tokens, pid, 10)
    assert reserve(tokens, oid, [(pid, 1)], key).status_code == 201
    r = reserve(tokens, oid, [(pid, 2)], key)
    assert r.status_code == 409 and r.json()["code"] == "IDEMPOTENCY_KEY_REUSED"


def test_last_piece_goes_to_exactly_one_of_two_concurrent_requests(tokens):
    pid = next(_pid)
    receive(tokens, pid, 1)
    oids = [next(_oid), next(_oid)]
    with ThreadPoolExecutor(2) as pool:
        codes = sorted(r.status_code for r in pool.map(lambda o: reserve(tokens, o, [(pid, 1)]), oids))
    assert codes == [201, 409]
    s = stock_of(tokens["analyst"], pid)
    assert (s["quantity_reserved"], s["quantity_available"]) == (1, 0)


def test_many_concurrent_reservations_never_oversell(tokens):
    pid = next(_pid)
    receive(tokens, pid, 5)
    oids = [next(_oid) for _ in range(20)]
    with ThreadPoolExecutor(10) as pool:
        results = list(pool.map(lambda o: reserve(tokens, o, [(pid, 1)]), oids))
    ok = [r for r in results if r.status_code == 201]
    assert len(ok) == 5 and all(r.status_code == 409 and r.json()["code"] == "INSUFFICIENT_STOCK" for r in results if r.status_code != 201)
    s = stock_of(tokens["analyst"], pid)
    assert (s["quantity_on_hand"], s["quantity_reserved"], s["quantity_available"]) == (5, 5, 0)


def test_same_idempotency_key_sent_concurrently_reserves_once(tokens):
    pid, oid, key = next(_pid), next(_oid), k()
    receive(tokens, pid, 10)
    with ThreadPoolExecutor(6) as pool:
        results = list(pool.map(lambda _: reserve(tokens, oid, [(pid, 2)], key), range(6)))
    assert sorted({r.status_code for r in results}) in ([200, 201], [201])
    assert len({r.json()["id"] for r in results if r.status_code in (200, 201)}) == 1
    assert stock_of(tokens["analyst"], pid)["quantity_reserved"] == 2


# ---- cycle de vie : confirmer, libérer (une seule fois), consommer -----------------------------------------------
def test_release_returns_stock_once_and_blocks_later_confirmation(tokens):
    pid, oid = next(_pid), next(_oid)
    receive(tokens, pid, 4)
    rid = reserve(tokens, oid, [(pid, 3)]).json()["id"]
    sa = tokens["service_account"]
    r1 = post(sa, f"/v1/inventory/reservations/{rid}/release", {"reason": "PAYMENT_DECLINED"})
    r2 = post(sa, f"/v1/inventory/reservations/{rid}/release", {"reason": "PAYMENT_DECLINED"})
    assert r1.status_code == r2.status_code == 200 and r1.json()["status"] == r2.json()["status"] == "RELEASED"
    s = stock_of(tokens["analyst"], pid)
    assert (s["quantity_reserved"], s["quantity_available"]) == (0, 4), "libéré une seule fois, jamais deux"
    c = post(sa, f"/v1/inventory/reservations/{rid}/confirm")
    assert c.status_code == 409 and c.json()["code"] == "RESERVATION_RELEASED"
    assert reserve(tokens, oid, [(pid, 1)]).status_code == 201, "après libération, la commande peut réserver à nouveau"


def test_concurrent_releases_decrement_only_once(tokens):
    pid, oid = next(_pid), next(_oid)
    receive(tokens, pid, 10)
    rid = reserve(tokens, oid, [(pid, 4)]).json()["id"]
    with ThreadPoolExecutor(8) as pool:
        codes = [r.status_code for r in pool.map(lambda _: post(tokens["service_account"], f"/v1/inventory/reservations/{rid}/release"), range(8))]
    assert set(codes) == {200}
    assert stock_of(tokens["analyst"], pid)["quantity_reserved"] == 0


def test_confirm_then_consume_decrements_physical_stock(tokens):
    pid, oid = next(_pid), next(_oid)
    receive(tokens, pid, 6)
    sa = tokens["service_account"]
    rid = reserve(tokens, oid, [(pid, 2)]).json()["id"]
    assert post(sa, f"/v1/inventory/reservations/{rid}/consume").status_code == 409, "seule une réservation confirmée peut être expédiée"
    assert post(sa, f"/v1/inventory/reservations/{rid}/confirm").json()["status"] == "CONFIRMED"
    assert post(sa, f"/v1/inventory/reservations/{rid}/confirm").status_code == 200, "confirmation idempotente"
    s = stock_of(tokens["analyst"], pid)
    assert (s["quantity_on_hand"], s["quantity_reserved"]) == (6, 2), "encore physiquement présent jusqu'à l'expédition"
    assert post(sa, f"/v1/inventory/reservations/{rid}/consume").json()["status"] == "CONSUMED"
    assert post(sa, f"/v1/inventory/reservations/{rid}/consume").status_code == 200
    s = stock_of(tokens["analyst"], pid)
    assert (s["quantity_on_hand"], s["quantity_reserved"], s["quantity_available"]) == (4, 0, 4)
    assert post(sa, f"/v1/inventory/reservations/{rid}/release").status_code == 409, "une réservation expédiée n'est pas libérable"


def test_unknown_reservation_is_404(tokens):
    assert post(tokens["service_account"], f"/v1/inventory/reservations/{uuid.uuid4()}/confirm").status_code == 404


def test_expired_reservation_is_swept_and_stock_returned_once(tokens):
    pid, oid = next(_pid), next(_oid)
    receive(tokens, pid, 5)
    rid = reserve(tokens, oid, [(pid, 3)]).json()["id"]
    with pg_connect("inventory_owner") as c:  # simule l'écoulement du délai de réservation
        q(c, "UPDATE reservations SET expires_at = now() - interval '1 minute' WHERE id = %s", (rid,))
        c.commit()
    c = post(tokens["service_account"], f"/v1/inventory/reservations/{rid}/confirm")
    assert c.status_code == 409 and c.json()["code"] in ("RESERVATION_EXPIRED", "RESERVATION_RELEASED"), "pas de confirmation d'une réservation échue"
    deadline = time.time() + 45
    while time.time() < deadline and get(tokens["analyst"], "/v1/inventory/reservations", order_id=oid).json()[0]["status"] != "EXPIRED":
        time.sleep(3)
    assert get(tokens["analyst"], "/v1/inventory/reservations", order_id=oid).json()[0]["status"] == "EXPIRED"
    s = stock_of(tokens["analyst"], pid)
    assert (s["quantity_reserved"], s["quantity_available"]) == (0, 5)
    time.sleep(16)  # un second passage du balayeur ne doit rien relibérer
    assert stock_of(tokens["analyst"], pid)["quantity_reserved"] == 0


def test_database_invariants_hold_after_all_service_tests(su):
    bad = q(su, """SELECT s.product_id, s.warehouse_id FROM inventory.stock s
                   LEFT JOIN (SELECT product_id, warehouse_id, sum(quantity_delta) d, sum(reserved_delta) r
                              FROM inventory.stock_movements GROUP BY 1,2) m USING (product_id, warehouse_id)
                   WHERE s.quantity_on_hand <> COALESCE(m.d,0) OR s.quantity_reserved <> COALESCE(m.r,0)""")
    assert bad == [], "stock = somme des mouvements, y compris pour les données créées par le service"
    bad = q(su, """SELECT s.product_id FROM inventory.stock s
                   LEFT JOIN (SELECT ri.product_id, ri.warehouse_id, sum(ri.quantity) q FROM inventory.reservation_items ri
                              JOIN inventory.reservations r ON r.id = ri.reservation_id WHERE r.status IN ('ACTIVE','CONFIRMED')
                              GROUP BY 1,2) l USING (product_id, warehouse_id)
                   WHERE s.quantity_reserved <> COALESCE(l.q, 0)""")
    assert bad == []


# ---- disponibilité agrégée (accessible aux clients) ------------------------------------------------------------------------
@pytest.mark.parametrize("role", ["customer", "sales", "analyst", "admin", "catalog_manager", "logistics", "service_account"])
def test_availability_is_readable_by_every_role_including_customers(tokens, role):
    r = get(tokens[role], "/v1/availability", product_ids="1001,1002")
    assert r.status_code == 200 and [a["product_id"] for a in r.json()] == [1001, 1002]


def test_availability_aggregates_warehouses_and_hides_warehouse_data(tokens, su):
    pid = next(_pid)
    receive(tokens, pid, 8, wid=1)
    receive(tokens, pid, 3, wid=3)
    reserve(tokens, next(_oid), [(pid, 2)])
    a = get(tokens["customer"], "/v1/availability", product_ids=str(pid)).json()[0]
    assert a == {"product_id": pid, "quantity_available": 9, "status": "IN_STOCK"}, "8 + 3 - 2 réservés"
    truth = q(su, "SELECT sum(quantity_on_hand - quantity_reserved) FROM inventory.stock WHERE product_id = %s", (pid,))[0][0]
    assert a["quantity_available"] == truth
    assert "warehouse" not in str(a).lower()


def test_availability_statuses_low_out_and_unknown(tokens):
    low, out = next(_pid), next(_pid)
    receive(tokens, low, 4)
    receive(tokens, out, 1)
    reserve(tokens, next(_oid), [(out, 1)])
    res = {a["product_id"]: a for a in get(tokens["customer"], "/v1/availability", product_ids=f"{low},{out},987654321").json()}
    assert res[low]["status"] == "LOW" and res[out]["status"] == "OUT_OF_STOCK" and res[987654321] == {"product_id": 987654321, "quantity_available": 0, "status": "OUT_OF_STOCK"}


def test_availability_validation_and_authentication(tokens):
    assert get(tokens["customer"], "/v1/availability", product_ids=",".join(str(i) for i in range(1, 102))).status_code == 422
    assert get(tokens["customer"], "/v1/availability", product_ids="0").status_code == 422
    assert get(tokens["customer"], "/v1/availability").status_code == 422
    assert httpx.get(f"{INVENTORY}/v1/availability", params={"product_ids": "1001"}, timeout=10).status_code == 401


# ---- journal des mouvements ---------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("role,expected", [("admin", 200), ("analyst", 200), ("logistics", 200), ("service_account", 200),
                                           ("customer", 403), ("sales", 403), ("catalog_manager", 403)])
def test_movements_rbac(tokens, role, expected):
    assert get(tokens[role], "/v1/inventory/movements").status_code == expected


def test_movements_are_deltas_ordered_newest_first_and_match_reservations(tokens, su):
    pid, oid = next(_pid), next(_oid)
    receive(tokens, pid, 6)
    rid = reserve(tokens, oid, [(pid, 2)]).json()["id"]
    post(tokens["service_account"], f"/v1/inventory/reservations/{rid}/release")
    page = get(tokens["analyst"], "/v1/inventory/movements", product_id=pid).json()
    kinds = [(m["movement_type"], m["quantity_delta"], m["reserved_delta"]) for m in page["items"]]
    assert kinds == [("RELEASE", 0, -2), ("RESERVE", 0, 2), ("RECEIPT", 6, 0)] and page["total"] == 3
    assert sum(m["quantity_delta"] for m in page["items"]) == 6, "somme des deltas = stock physique"
    times = [m["occurred_at"] for m in page["items"]]
    assert times == sorted(times, reverse=True)
    assert get(tokens["analyst"], "/v1/inventory/movements", page_size=101).status_code == 422
    p1 = get(tokens["analyst"], "/v1/inventory/movements", page=1, page_size=2, product_id=pid).json()
    p2 = get(tokens["analyst"], "/v1/inventory/movements", page=2, page_size=2, product_id=pid).json()
    assert len(p1["items"]) == 2 and len(p2["items"]) == 1

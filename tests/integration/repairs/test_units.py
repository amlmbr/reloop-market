"""Exemplaires physiques et traçabilité (stock-service) : cycle de vie, stock cohérent, historique immuable, concurrence, droits."""
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest

from conftest import INVENTORY, auth, certified_unit, check, make_product, receive_unit, stock, su_query, sub_of, unit


def reserve(tokens, unit_id, repair_id, key=None, role="service_account", ttl=None):
    body = {"repair_id": repair_id, **({"ttl_minutes": ttl} if ttl else {})}
    return httpx.post(f"{INVENTORY}/v1/inventory/units/{unit_id}/reserve", json=body, headers={**auth(tokens[role]), "Idempotency-Key": key or f"r-{uuid.uuid4().hex}"}, timeout=30)


def release(tokens, unit_id, role="service_account"):
    return httpx.post(f"{INVENTORY}/v1/inventory/units/{unit_id}/release", json={"reason": "test"}, headers=auth(tokens[role]), timeout=30)


def install(tokens, unit_id, repair_id, role="logistics", on="Machine X"):
    return httpx.post(f"{INVENTORY}/v1/inventory/units/{unit_id}/install", json={"repair_id": repair_id, "installed_on": on}, headers=auth(tokens[role]), timeout=30)


@pytest.fixture()
def pid(tokens):
    return make_product(tokens, "REP Pompe exemplaires", 9000)


def test_a_received_unit_is_not_stock_until_a_quality_check_certifies_it(tokens, pid):
    u = receive_unit(tokens, pid)
    assert u["status"] == "PENDING_QC" and u["grade"] is None
    assert stock(tokens, pid) is None, "un exemplaire non contrôlé ne doit pas être compté au stock"
    d = check(tokens, u["id"], "PASS", "B").json()
    assert d["status"] == "IN_STOCK" and d["grade"] == "B" and d["certified_at"]
    line = stock(tokens, pid)
    assert (line["quantity_on_hand"], line["quantity_reserved"], line["quantity_available"]) == (1, 0, 1)
    assert [h["event_type"] for h in d["history"]] == ["RECEIVED", "QUALITY_CHECK"]
    assert d["quality_checks"][0]["inspector"] == sub_of(tokens["logistics"]) and d["quality_checks"][0]["result"] == "PASS"


def test_a_failed_check_rejects_the_unit_and_a_late_failure_removes_it_from_stock(tokens, pid):
    u = receive_unit(tokens, pid)
    assert check(tokens, u["id"], "FAIL").json()["status"] == "REJECTED" and stock(tokens, pid) is None
    ok = certified_unit(tokens, pid)
    assert stock(tokens, pid)["quantity_on_hand"] == 1
    rejected = check(tokens, ok["id"], "FAIL", kind="PRESSURE").json()
    assert rejected["status"] == "REJECTED" and stock(tokens, pid)["quantity_on_hand"] == 0
    assert check(tokens, ok["id"], "PASS").status_code == 409  # un exemplaire rejeté n'est plus contrôlable


def test_input_validation_and_serial_uniqueness(tokens, pid):
    u = receive_unit(tokens, pid, serial="SN-UNIQUE-" + uuid.uuid4().hex[:6])
    dup = httpx.post(f"{INVENTORY}/v1/inventory/units", json={"product_id": pid, "warehouse_id": 3, "serial_number": u["serial_number"]}, headers=auth(tokens["logistics"]), timeout=30)
    assert dup.status_code == 409 and dup.json()["code"] == "SERIAL_EXISTS"
    bad_wh = httpx.post(f"{INVENTORY}/v1/inventory/units", json={"product_id": pid, "warehouse_id": 99999, "serial_number": "SN-X-" + uuid.uuid4().hex[:6]}, headers=auth(tokens["logistics"]), timeout=30)
    assert bad_wh.status_code == 422 and bad_wh.json()["code"] == "UNKNOWN_WAREHOUSE"
    assert check(tokens, u["id"], "PASS", grade=None).status_code == 422          # PASS sans grade
    assert check(tokens, u["id"], "PASS", "Z").status_code == 422                 # grade inconnu
    assert check(tokens, u["id"], "PASS", "A", kind="MAGIC").status_code == 422   # type inconnu
    assert httpx.post(f"{INVENTORY}/v1/inventory/units", json={"product_id": 0, "warehouse_id": 3, "serial_number": ""}, headers=auth(tokens["logistics"]), timeout=30).status_code == 422
    assert httpx.get(f"{INVENTORY}/v1/inventory/units/{uuid.uuid4()}", headers=auth(tokens["admin"]), timeout=30).status_code == 404


def test_reservation_is_an_ordinary_reservation_with_consistent_stock_and_is_idempotent(tokens, pid):
    pending = receive_unit(tokens, pid)
    repair_id = str(uuid.uuid4())
    refused = reserve(tokens, pending["id"], repair_id)
    assert refused.status_code == 409 and refused.json()["code"] == "UNIT_NOT_AVAILABLE"  # pas certifié : non réservable

    u = certified_unit(tokens, pid, "A")
    key = "same-key-" + uuid.uuid4().hex
    r1 = reserve(tokens, u["id"], repair_id, key)
    assert r1.status_code == 200 and r1.json()["status"] == "RESERVED" and r1.json()["reservation_id"]
    line = stock(tokens, pid)
    assert (line["quantity_on_hand"], line["quantity_reserved"], line["quantity_available"]) == (1, 1, 0)
    assert reserve(tokens, u["id"], repair_id, key).json() == r1.json()                      # même clé : même réponse
    assert reserve(tokens, u["id"], repair_id, "autre-" + uuid.uuid4().hex).status_code == 200  # même réparation, autre clé : rejeu sans effet
    other = reserve(tokens, u["id"], str(uuid.uuid4()))
    assert other.status_code == 409 and other.json()["code"] == "UNIT_NOT_AVAILABLE"           # une autre réparation : refus
    second = certified_unit(tokens, pid, "B")
    more = reserve(tokens, second["id"], repair_id)                                              # ADR-032 : une réparation peut réserver plusieurs exemplaires (un par besoin, quantité)
    assert more.status_code == 200 and more.json()["status"] == "RESERVED"
    assert reserve(tokens, second["id"], str(uuid.uuid4())).json()["code"] == "UNIT_NOT_AVAILABLE"   # mais un exemplaire n'est jamais réservé par deux réparations
    # invariant : stock réservé = Σ des réservations vivantes (commandes ET réparations)
    live = su_query("SELECT coalesce(sum(i.quantity),0) FROM inventory.reservation_items i JOIN inventory.reservations r ON r.id = i.reservation_id "
                    "WHERE r.status IN ('ACTIVE','CONFIRMED') AND i.product_id = %s", (pid,))[0][0]
    assert live == stock(tokens, pid)["quantity_reserved"] == 2
    res = su_query("SELECT repair_id, order_id, status FROM inventory.reservations WHERE id = %s", (r1.json()["reservation_id"],))[0]
    assert str(res[0]) == repair_id and res[1] is None and res[2] == "ACTIVE"


def test_release_returns_the_unit_to_stock_once_and_publishes_one_event(tokens, pid):
    u = certified_unit(tokens, pid)
    repair_id = str(uuid.uuid4())
    reserve(tokens, u["id"], repair_id)
    back = release(tokens, u["id"]).json()
    assert back["status"] == "IN_STOCK" and back["reservation_id"] is None
    assert stock(tokens, pid)["quantity_reserved"] == 0
    assert release(tokens, u["id"]).json()["status"] == "IN_STOCK"        # rejeu : aucun effet
    assert stock(tokens, pid)["quantity_reserved"] == 0, "le stock n'est jamais libéré deux fois"
    events = su_query("SELECT count(*) FROM inventory.outbox_events WHERE event_type = 'unit.released' AND payload->>'unit_id' = %s", (u["id"],))[0][0]
    assert events == 1
    hist = [h["event_type"] for h in unit(tokens, u["id"])["history"]]
    assert hist == ["RECEIVED", "QUALITY_CHECK", "RESERVED", "RELEASED"]


def test_install_consumes_the_part_and_traces_where_it_went(tokens, pid):
    u = certified_unit(tokens, pid)
    repair_id = str(uuid.uuid4())
    assert install(tokens, u["id"], repair_id).status_code == 409       # pas réservé : refus
    reserve(tokens, u["id"], repair_id)
    assert install(tokens, u["id"], str(uuid.uuid4())).status_code == 409   # mauvaise réparation
    done = install(tokens, u["id"], repair_id, on="Machine Pro X200 n° 4711")
    assert done.status_code == 200 and done.json()["status"] == "INSTALLED" and done.json()["installed_on"] == "Machine Pro X200 n° 4711"
    line = stock(tokens, pid)
    assert (line["quantity_on_hand"], line["quantity_reserved"]) == (0, 0)
    assert install(tokens, u["id"], repair_id, on="Machine Pro X200 n° 4711").status_code == 200  # rejeu
    assert stock(tokens, pid)["quantity_on_hand"] == 0
    assert [h["event_type"] for h in unit(tokens, u["id"])["history"]][-1] == "INSTALLED"
    assert reserve(tokens, u["id"], str(uuid.uuid4())).status_code == 409  # une pièce installée n'est plus réservable


def test_an_expired_reservation_returns_the_unit_to_stock_through_the_sweeper(tokens, pid):
    u = certified_unit(tokens, pid)
    r = reserve(tokens, u["id"], str(uuid.uuid4())).json()
    su_query("UPDATE inventory.reservations SET expires_at = now() - interval '1 minute' WHERE id = %s RETURNING id", (r["reservation_id"],))
    deadline = time.time() + 60
    while time.time() < deadline and unit(tokens, u["id"])["status"] != "IN_STOCK":
        time.sleep(3)
    d = unit(tokens, u["id"])
    assert d["status"] == "IN_STOCK" and stock(tokens, pid)["quantity_reserved"] == 0
    assert any(h["event_type"] == "RELEASED" and h["detail"].get("reason") == "EXPIRED" for h in d["history"])


def test_concurrent_reservations_of_one_unit_have_a_single_winner(tokens, pid):
    u = certified_unit(tokens, pid)
    with ThreadPoolExecutor(8) as ex:
        codes = sorted(ex.map(lambda _: reserve(tokens, u["id"], str(uuid.uuid4())).status_code, range(8)))
    assert codes == [200] + [409] * 7
    assert stock(tokens, pid)["quantity_reserved"] == 1 and unit(tokens, u["id"])["status"] == "RESERVED"


def test_unit_events_are_emitted_for_every_step(tokens, pid):
    u = certified_unit(tokens, pid)
    rid = str(uuid.uuid4())
    reserve(tokens, u["id"], rid)
    install(tokens, u["id"], rid)
    types = {r[0] for r in su_query("SELECT event_type FROM inventory.outbox_events WHERE payload->>'unit_id' = %s", (u["id"],))}
    assert {"unit.received", "unit.quality_checked", "unit.reserved", "unit.installed"} <= types


def test_roles_on_unit_routes(tokens, pid):
    u = certified_unit(tokens, pid)
    rid = str(uuid.uuid4())
    url = f"{INVENTORY}/v1/inventory/units"
    anon = httpx.get(url, timeout=30)
    assert anon.status_code == 401
    reads = {"admin": 200, "catalog_manager": 200, "analyst": 200, "logistics": 200, "service_account": 200, "sales": 403, "customer": 403}
    for role, expected in reads.items():
        assert httpx.get(url, headers=auth(tokens[role]), timeout=30).status_code == expected, f"lecture {role}"
        assert httpx.get(f"{url}/{u['id']}", headers=auth(tokens[role]), timeout=30).status_code == expected, f"détail {role}"
    body = {"product_id": pid, "warehouse_id": 3, "serial_number": "SN-ROLE-" + uuid.uuid4().hex[:6]}
    for role in ("analyst", "catalog_manager", "sales", "customer", "service_account"):
        assert httpx.post(url, json=body, headers=auth(tokens[role]), timeout=30).status_code == 403, f"réception {role}"
        assert check(tokens, u["id"], role=role).status_code == 403, f"contrôle {role}"
    for role in ("logistics", "analyst", "sales", "customer"):
        assert reserve(tokens, u["id"], rid, role=role).status_code == 403, f"réservation {role}"
    assert reserve(tokens, u["id"], rid, role="admin").status_code == 200
    for role in ("analyst", "sales", "customer"):
        assert install(tokens, u["id"], rid, role=role).status_code == 403, f"installation {role}"
    assert release(tokens, u["id"], role="logistics").status_code == 403

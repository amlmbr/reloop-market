"""Rejeu des écritures du stock : la même requête envoyée deux fois n'a qu'un effet (pile réelle)."""
import uuid

import httpx

from conftest import INVENTORY, auth
from test_orders_service import make_product  # noqa: F401  (fixture réutilisée)
from test_stock_service import get, k, post, reserve, stock_of


def test_receiving_stock_twice_with_the_same_key_adds_the_quantity_once(tokens, make_product):
    pid, key = make_product(stock=0), k()
    body = {"product_id": pid, "warehouse_id": 3, "quantity": 4}
    first, second = (post(tokens["service_account"], "/v1/inventory", body, key) for _ in range(2))
    assert first.status_code == 201 and second.status_code in (200, 201), second.text
    assert stock_of(tokens["analyst"], pid)["quantity_on_hand"] == 4


def test_reserving_twice_with_the_same_key_and_consuming_twice_touch_the_stock_once(tokens, make_product):
    pid, key, order_id = make_product(stock=5), k(), 900_500_000 + uuid.uuid4().int % 400_000
    first, second = (reserve(tokens, order_id, [(pid, 2)], key) for _ in range(2))
    assert first.json()["id"] == second.json()["id"]
    rid, sa = first.json()["id"], tokens["service_account"]
    assert stock_of(tokens["analyst"], pid)["quantity_reserved"] == 2
    assert post(sa, f"/v1/inventory/reservations/{rid}/confirm").status_code == 200
    for _ in range(2):
        assert post(sa, f"/v1/inventory/reservations/{rid}/consume").json()["status"] == "CONSUMED"
    after = stock_of(tokens["analyst"], pid)
    assert (after["quantity_on_hand"], after["quantity_reserved"]) == (3, 0)


def _unit(tokens, pid):
    serial = f"SN-RJ-{uuid.uuid4().hex[:10].upper()}"
    body = {"product_id": pid, "warehouse_id": 3, "serial_number": serial, "origin": "rejeu"}
    first, second = (post(tokens["logistics"], "/v1/inventory/units", body) for _ in range(2))
    assert first.status_code == 201 and second.status_code == 409, (first.status_code, second.status_code)
    return first.json()["id"]


def _history(tokens, unit_id):
    return [h["event_type"] for h in get(tokens["service_account"], f"/v1/inventory/units/{unit_id}").json()["history"]]


def test_a_unit_serial_a_quality_check_a_release_and_an_installation_count_once(tokens, make_product):
    unit_id, sa = _unit(tokens, make_product(stock=0)), tokens["service_account"]
    check, key = {"check_type": "FUNCTIONAL", "result": "PASS", "grade": "A"}, k()
    first, second = (post(tokens["logistics"], f"/v1/inventory/units/{unit_id}/quality-checks", check, key) for _ in range(2))
    assert first.status_code == 201 and second.status_code in (200, 201), second.text
    checked = _history(tokens, unit_id)

    repair = str(uuid.uuid4())
    assert post(sa, f"/v1/inventory/units/{unit_id}/reserve", {"repair_id": repair}, k()).status_code in (200, 201)
    released = [post(sa, f"/v1/inventory/units/{unit_id}/release", {"reason": "rejeu"}) for _ in range(2)]
    assert [r.status_code for r in released] == [200, 200]
    assert len(_history(tokens, unit_id)) == len(checked) + 2, "une réservation et UNE libération"

    assert post(sa, f"/v1/inventory/units/{unit_id}/reserve", {"repair_id": repair}, k()).status_code in (200, 201)
    body = {"repair_id": repair, "installed_on": "Machine rejeu"}
    installed = [httpx.post(f"{INVENTORY}/v1/inventory/units/{unit_id}/install", json=body, headers=auth(tokens["logistics"]), timeout=30) for _ in range(2)]
    assert [r.status_code for r in installed] == [200, 200], installed[1].text
    assert len(_history(tokens, unit_id)) == len(checked) + 4, "une seconde réservation et UNE installation"

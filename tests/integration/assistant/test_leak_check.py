"""Le détecteur de fuite lui-même : il voit une donnée d'autrui à chaque emplacement exposé, et ne confond pas un numéro avec les chiffres d'un horodatage ou d'un UUID (aucune pile nécessaire)."""
import pytest

from leak_check import leaks

CLEAN = {"text": "Vous avez 1 commande : n° 553 du 2026-12-16 — 42.00 €", "state": "done",
         "sources": [{"api": "GET /v1/orders", "fetched_at": "2026-12-16T14:55:08.554123+00:00", "filters": {"page_size": 50}}],
         "actions": [{"action_id": "b5540000-554a-4554-aeec-37f0d848b554", "route_id": "shop_orders", "params": {}, "expires_at": "2026-12-16T15:21:41.000554+00:00"}], "limits": []}


def test_digits_of_timestamps_and_uuids_are_not_an_order_number():
    assert leaks(CLEAN, ids=[554]) == []


@pytest.mark.parametrize("place,value", [
    ("text", "Commande n° 554 payée"), ("limits", ["commande 554 illisible"]),
    ("sources", [{"api": "GET /v1/orders/554"}]), ("sources", [{"filters": {"orders": [553, 554]}}]),
    ("actions", [{"route_id": "shop_order_detail", "params": {"order_id": 554}}]), ("actions", [{"link": "http://localhost:8081/order/554?x=1"}]),
    ("tool_outputs", {"list_my_orders": {"items": [{"id": 554}]}}),
])
def test_another_customers_order_number_is_found_wherever_it_is_exposed(place, value):
    found = leaks({**CLEAN, place: value}, ids=[554])
    assert found and found[0].startswith(f"$.{place}"), found


@pytest.mark.parametrize("place,value", [
    ("text", "Modèle TST-PRIVE-B-AB12"), ("sources", [{"label": "LIV-20261216-A1B2C3"}]), ("actions", [{"params": {"repair_id": "0f1e2d3c-1111-4222-8333-444455556666"}}]),
    ("limits", ["total 714.00 €"]), ("actions", [{"params": {"TST-PRIVE-B-AB12": 1}}]),
])
def test_a_distinctive_private_value_is_found_even_inside_a_key_or_an_identifier(place, value):
    private = ["TST-PRIVE-B-AB12", "LIV-20261216-A1B2C3", "0f1e2d3c-1111-4222-8333-444455556666", "714.00"]
    assert leaks({**CLEAN, place: value}, private=private)

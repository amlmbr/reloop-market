"""Les événements de traçabilité et de réparation (incrément 5) traversent toute la chaîne : outbox -> Kafka -> Spark -> curated, sans rejet."""
import importlib.util
import uuid

from conftest import ROOT, kc, table, wait_until

_spec = importlib.util.spec_from_file_location("repairs_conftest", ROOT / "tests" / "integration" / "repairs" / "conftest.py")
rc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rc)

WANTED = {"unit.received", "unit.quality_checked", "unit.reserved", "unit.installed", "repair.requested", "repair.matched", "repair.accepted", "repair.completed"}


def test_unit_and_repair_events_reach_curated_and_none_is_quarantined():
    pw = kc.seed_password()
    tokens = {name: kc.login(client, user, pw).access_token for name, client, user in (
        ("catalog_manager", "reloop-admin-web", "catalog.demo"), ("logistics", "reloop-admin-web", "logistics.demo"), ("customer", "reloop-customer-web", "customer.a"))}
    model = rc.new_model()
    pid = rc.make_product(tokens, "DATA Pompe réparation", 9000, [(model, True)])
    unit = rc.certified_unit(tokens, pid, "A")
    repair = rc.create_repair(tokens, "customer", model).json()
    assert repair["status"] == "MATCHED"
    assert rc.accept(tokens, "customer", repair["id"], repair["proposals"][0]["id"]).status_code == 200
    assert rc.post(tokens, "logistics", f"/v1/repairs/{repair['id']}/complete").status_code == 200

    def mine(row):
        return unit["id"] in (row["payload"] or "") or repair["id"] in (row["payload"] or "")

    def seen():
        rows = [r for r in table("curated", "events") if r["event_type"] in WANTED and mine(r)]
        return rows if {r["event_type"] for r in rows} >= WANTED else None

    rows = wait_until(seen, 240, 5, "les 8 types d'événements de traçabilité et de réparation dans curated")
    ids = [r["event_id"] for r in rows]
    assert len(ids) == len(set(ids)), "doublon dans curated"
    assert not [q for q in table("staging", "quarantine") if unit["id"] in q["value"] or repair["id"] in q["value"]], "un événement valide a été mis en quarantaine"
    # le stock suit : réception certifiée (+1), réservation (reserved +1), installation (-1 / -1) : les deltas de stock de cette référence somment à zéro
    moves = [r for r in table("curated", "events") if r["event_type"] == "stock.movement" and r["product_id"] == pid]
    assert sum(m["quantity_delta"] for m in moves) == 0 and sum(m["reserved_delta"] for m in moves) == 0

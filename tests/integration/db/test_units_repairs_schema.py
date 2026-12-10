"""Schémas inventory (exemplaires) et repairs : droits minimaux, contraintes, immuabilité de la traçabilité, déclencheur de libération."""
import uuid

import psycopg
import pytest

from common import pg_connect

WAREHOUSE = 1


def _try(role, sql, params=None):
    """SQLSTATE de l'échec, ou None si la requête réussit ; toujours annulée."""
    with pg_connect(role) as c:
        try:
            c.execute(sql, params)
            return None
        except psycopg.Error as e:
            return e.sqlstate
        finally:
            c.rollback()


# ---- droits ------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("role", ["orders_svc", "inventory_svc", "payments_svc", "insights_svc", "analytics_writer"])
def test_no_other_role_can_read_the_repairs_schema(role):
    assert _try(role, "SELECT * FROM repairs.repair_requests LIMIT 1") == "42501"


@pytest.mark.parametrize("table", ["orders.orders", "inventory.units", "inventory.stock", "payments.payments", "analytics.alerts"])
def test_repairs_service_cannot_read_other_schemas(table):
    assert _try("repairs_svc", f"SELECT * FROM {table} LIMIT 1") == "42501"


def test_traceability_tables_are_append_only_for_the_services():
    for sql in ("UPDATE inventory.quality_checks SET notes = 'x'", "DELETE FROM inventory.quality_checks", "UPDATE inventory.unit_events SET actor = 'x'", "DELETE FROM inventory.unit_events"):
        assert _try("inventory_svc", sql) == "42501", sql
    for sql in ("UPDATE repairs.repair_events SET actor = 'x'", "DELETE FROM repairs.repair_events"):
        assert _try("repairs_svc", sql) == "42501", sql
    assert _try("inventory_svc", "SELECT count(*) FROM inventory.unit_events") is None
    assert _try("repairs_svc", "SELECT count(*) FROM repairs.repair_events") is None


def test_repairs_service_cannot_change_the_schema():
    assert _try("repairs_svc", "CREATE TABLE repairs.x (a int)") == "42501"
    assert _try("repairs_svc", "DROP TABLE repairs.repair_requests") == "42501"


# ---- contraintes (rôle propriétaire : les contraintes protègent même un accès privilégié) -----------------------------------
def _unit(status="PENDING_QC", grade=None, serial=None, certified=False, wh=WAREHOUSE):
    return ("INSERT INTO inventory.units (id, product_id, warehouse_id, serial_number, status, grade, certified_at) VALUES (%s, 1, %s, %s, %s, %s, %s)",
            (uuid.uuid4(), wh, serial or "SN-DB-" + uuid.uuid4().hex[:8], status, grade, "now()" if False else (None if not certified else __import__("datetime").datetime.now(__import__("datetime").timezone.utc))))


def test_a_certified_unit_must_carry_a_grade_and_a_valid_state():
    assert _try("inventory_owner", *_unit("IN_STOCK", None, certified=True)) == "23514"
    assert _try("inventory_owner", *_unit("IN_STOCK", "A", certified=False)) == "23514"
    assert _try("inventory_owner", *_unit("IN_STOCK", "Z", certified=True)) == "23514"
    assert _try("inventory_owner", *_unit("TELEPORTED")) == "23514"
    assert _try("inventory_owner", *_unit("IN_STOCK", "A", certified=True, wh=99999)) == "23503"
    assert _try("inventory_owner", *_unit("IN_STOCK", "A", certified=True)) is None  # le cas valide passe (annulé)


def test_serial_numbers_are_unique_and_never_blank():
    serial = "SN-DUP-" + uuid.uuid4().hex[:6]
    with pg_connect("inventory_owner") as c:
        try:
            sql, params = _unit(serial=serial)
            c.execute(sql, params)
            sql2, params2 = _unit(serial=serial)
            with pytest.raises(psycopg.errors.UniqueViolation):
                c.execute(sql2, params2)
        finally:
            c.rollback()
    assert _try("inventory_owner", *_unit(serial="   ")) == "23514"


def test_quality_check_rules():
    with pg_connect("inventory_owner") as c:
        try:
            sql, params = _unit()
            c.execute(sql, params)
            uid = params[0]
            for check, expected in ((("FUNCTIONAL", "PASS", None), psycopg.errors.CheckViolation), (("MAGIC", "PASS", "A"), psycopg.errors.CheckViolation),
                                    (("FUNCTIONAL", "MAYBE", None), psycopg.errors.CheckViolation), (("FUNCTIONAL", "PASS", "D"), psycopg.errors.CheckViolation)):
                with pytest.raises(expected), c.transaction():
                    c.execute("INSERT INTO inventory.quality_checks (unit_id, check_type, result, grade, inspector) VALUES (%s, %s, %s, %s, 'inspecteur')", (uid, *check))
            with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
                c.execute("INSERT INTO inventory.quality_checks (unit_id, check_type, result, grade, inspector) VALUES (%s, 'VISUAL', 'FAIL', NULL, '  ')", (uid,))
            c.execute("INSERT INTO inventory.quality_checks (unit_id, check_type, result, grade, inspector) VALUES (%s, 'VISUAL', 'FAIL', NULL, 'inspecteur')", (uid,))
        finally:
            c.rollback()


def test_a_reservation_belongs_to_an_order_or_a_repair_never_both_nor_neither():
    sql = "INSERT INTO inventory.reservations (id, order_id, repair_id, idempotency_ref, status, expires_at) VALUES (%s, %s, %s, %s, 'ACTIVE', now() + interval '1 hour')"
    assert _try("inventory_owner", sql, (uuid.uuid4(), 5, uuid.uuid4(), "ref-" + uuid.uuid4().hex)) == "23514"
    assert _try("inventory_owner", sql, (uuid.uuid4(), None, None, "ref-" + uuid.uuid4().hex)) == "23514"
    assert _try("inventory_owner", sql, (uuid.uuid4(), None, uuid.uuid4(), "ref-" + uuid.uuid4().hex)) is None
    assert _try("inventory_owner", sql, (uuid.uuid4(), 987654321, None, "ref-" + uuid.uuid4().hex)) is None


def test_a_repair_may_hold_several_live_reservations_but_an_order_only_one():
    """ADR-032 : une réparation réserve un exemplaire PAR besoin (et par unité de quantité) : plusieurs réservations vivantes sont permises. L'exclusivité est celle de l'exemplaire
    (verrou et statut côté service). Une commande, elle, n'a toujours qu'une réservation vivante (autre index, testé plus haut)."""
    repair_id = uuid.uuid4()
    sql = "INSERT INTO inventory.reservations (id, order_id, repair_id, idempotency_ref, status, expires_at) VALUES (%s, NULL, %s, %s, 'ACTIVE', now() + interval '1 hour')"
    with pg_connect("inventory_owner") as c:
        try:
            c.execute(sql, (uuid.uuid4(), repair_id, "r1-" + uuid.uuid4().hex))
            c.execute(sql, (uuid.uuid4(), repair_id, "r2-" + uuid.uuid4().hex))
            assert c.execute("SELECT count(*) FROM inventory.reservations WHERE repair_id = %s AND status = 'ACTIVE'", (repair_id,)).fetchone()[0] == 2
            with pytest.raises(psycopg.errors.UniqueViolation):          # la même référence d'idempotence ne crée jamais une seconde réservation
                c.execute(sql, (uuid.uuid4(), repair_id, "r1-dup"))
                c.execute(sql, (uuid.uuid4(), repair_id, "r1-dup"))
        finally:
            c.rollback()


def test_the_release_trigger_returns_the_unit_to_stock_and_writes_history_and_event():
    """Quel que soit le chemin (annulation, libération, balayeur d'expiration), la fin d'une réservation rend l'exemplaire."""
    uid, rid, repair_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    with pg_connect("inventory_owner") as c:
        try:
            c.execute("INSERT INTO inventory.reservations (id, order_id, repair_id, idempotency_ref, status, expires_at) VALUES (%s, NULL, %s, %s, 'ACTIVE', now() + interval '1 hour')",
                      (rid, repair_id, "trg-" + uuid.uuid4().hex))
            c.execute("INSERT INTO inventory.units (id, product_id, warehouse_id, serial_number, status, grade, certified_at, reservation_id) VALUES (%s, 1, %s, %s, 'RESERVED', 'A', now(), %s)",
                      (uid, WAREHOUSE, "SN-TRG-" + uuid.uuid4().hex[:8], rid))
            c.execute("UPDATE inventory.reservations SET status = 'EXPIRED', released_at = now(), release_reason = 'EXPIRED' WHERE id = %s", (rid,))
            status, res = c.execute("SELECT status, reservation_id FROM inventory.units WHERE id = %s", (uid,)).fetchone()
            assert (status, res) == ("IN_STOCK", None)
            hist = c.execute("SELECT event_type, from_status, to_status, actor FROM inventory.unit_events WHERE unit_id = %s", (uid,)).fetchall()
            assert hist == [("RELEASED", "RESERVED", "IN_STOCK", "system")]
            ev = c.execute("SELECT count(*) FROM inventory.outbox_events WHERE event_type = 'unit.released' AND payload->>'unit_id' = %s", (str(uid),)).fetchone()[0]
            assert ev == 1
        finally:
            c.rollback()


def test_repairs_schema_invariants():
    rid = uuid.uuid4()
    ins_req = "INSERT INTO repairs.repair_requests (id, created_by, requester_label, equipment_model, symptom, status{extra}) VALUES (%s, 's', 'l', 'M', 'x', %s{vals})"
    assert _try("repairs_owner", ins_req.format(extra="", vals=""), (rid, "TELEPORTED")) == "23514"
    assert _try("repairs_owner", ins_req.format(extra="", vals=""), (rid, "COMPLETED")) == "23514"       # COMPLETED exige completed_at
    assert _try("repairs_owner", ins_req.format(extra=", budget_cents", vals=", 0"), (rid, "SUBMITTED")) == "23514"
    assert _try("repairs_owner", ins_req.format(extra=", category", vals=", 'ROCKET'"), (rid, "SUBMITTED")) == "23514"
    with pg_connect("repairs_owner") as c:
        try:
            c.execute(ins_req.format(extra="", vals=""), (rid, "SUBMITTED"))
            prop = ("INSERT INTO repairs.repair_proposals (id, request_id, rank, product_id, product_sku, product_name, unit_id, unit_serial, warehouse_id, grade, price_cents, match_type, score, explanation, status, reservation_id) "
                    "VALUES (%s, %s, %s, 1, 'S', 'N', %s, 'SN', 1, 'A', 100, 'EXACT', 90, '{}'::jsonb, %s, %s)")
            c.execute(prop, (uuid.uuid4(), rid, 1, uuid.uuid4(), "ACCEPTED", uuid.uuid4()))
            with pytest.raises(psycopg.errors.UniqueViolation), c.transaction():          # une seule proposition acceptée par demande
                c.execute(prop, (uuid.uuid4(), rid, 2, uuid.uuid4(), "ACCEPTED", uuid.uuid4()))
            with pytest.raises(psycopg.errors.CheckViolation), c.transaction():           # ACCEPTED exige une réservation
                c.execute(prop, (uuid.uuid4(), rid, 3, uuid.uuid4(), "ACCEPTED", None))
            with pytest.raises(psycopg.errors.CheckViolation), c.transaction():           # score borné
                c.execute(prop.replace("90", "190"), (uuid.uuid4(), rid, 4, uuid.uuid4(), "PROPOSED", None))
        finally:
            c.rollback()

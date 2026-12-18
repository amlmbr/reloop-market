"""Structure, migrations, isolation des rôles et contraintes PostgreSQL (vrai moteur, aucun mock)."""
import subprocess
from pathlib import Path

import psycopg
import pytest
from psycopg import errors

ROOT = Path(__file__).resolve().parents[3]
SCHEMAS = {"orders", "inventory", "payments"}


def q(conn, sql, params=None):
    with conn.cursor() as cur:
        cur.execute(sql, params)
        return cur.fetchall() if cur.description else None


# ---------------------------------------------------------------------------------------------
# Schémas et rôles
# ---------------------------------------------------------------------------------------------
def test_expected_schemas_exist_and_auth_schema_does_not(su):
    names = {r[0] for r in q(su, "SELECT nspname FROM pg_namespace WHERE nspname !~ '^pg_' AND nspname <> 'information_schema'")}
    assert SCHEMAS <= names
    assert "auth" not in names, "l'identité est gérée par Keycloak : aucun schéma auth applicatif"


def test_keycloak_database_exists_with_dedicated_owner(su):
    owner = q(su, "SELECT pg_get_userbyid(datdba) FROM pg_database WHERE datname='keycloak'")
    assert owner == [("keycloak",)]


@pytest.mark.parametrize("role", ["orders_owner", "orders_svc", "inventory_owner", "inventory_svc",
                                  "payments_owner", "payments_svc", "keycloak"])
def test_roles_are_not_privileged(su, role):
    row = q(su, "SELECT rolsuper, rolcreatedb, rolcreaterole, rolreplication, rolbypassrls FROM pg_roles WHERE rolname=%s", (role,))
    assert row == [(False, False, False, False, False)]


@pytest.mark.parametrize("svc,schema", [("orders_svc", "orders"), ("inventory_svc", "inventory"), ("payments_svc", "payments"),
                                        ("orders_owner", "orders"), ("inventory_owner", "inventory"), ("payments_owner", "payments")])
def test_search_path_is_explicit_per_role(request, svc, schema):
    conn = request.getfixturevalue(svc)
    assert q(conn, "SHOW search_path") == [(schema,)]


def test_schema_owned_by_matching_owner_role(su):
    rows = dict(q(su, "SELECT nspname, pg_get_userbyid(nspowner) FROM pg_namespace WHERE nspname = ANY(%s)", (list(SCHEMAS),)))
    assert rows == {"orders": "orders_owner", "inventory": "inventory_owner", "payments": "payments_owner"}


# ---------------------------------------------------------------------------------------------
# Isolation interschémas
# ---------------------------------------------------------------------------------------------
CROSS = [("orders_svc", "inventory.stock"), ("orders_svc", "payments.payments"), ("inventory_svc", "orders.orders"),
         ("inventory_svc", "payments.payments"), ("payments_svc", "orders.orders"), ("payments_svc", "inventory.stock"),
         ("orders_owner", "inventory.stock"), ("inventory_owner", "payments.payments"), ("payments_owner", "orders.customers")]


@pytest.mark.parametrize("role,table", CROSS)
def test_cross_schema_read_is_denied(request, role, table):
    conn = request.getfixturevalue(role)
    with pytest.raises(errors.InsufficientPrivilege):
        q(conn, f"SELECT 1 FROM {table} LIMIT 1")


@pytest.mark.parametrize("role", ["orders_svc", "inventory_svc", "payments_svc"])
def test_runtime_role_cannot_create_objects(request, role):
    conn = request.getfixturevalue(role)
    schema = role.split("_")[0]
    with pytest.raises(errors.InsufficientPrivilege):
        q(conn, f"CREATE TABLE {schema}.evil (id int)")
    conn.rollback()
    with pytest.raises(errors.InsufficientPrivilege):
        q(conn, "CREATE TABLE public.evil (id int)")


def test_runtime_role_cannot_drop_or_alter_tables(orders_svc):
    with pytest.raises(errors.InsufficientPrivilege):
        q(orders_svc, "DROP TABLE orders.customers")
    orders_svc.rollback()
    with pytest.raises(errors.InsufficientPrivilege):
        q(orders_svc, "ALTER TABLE orders.customers ADD COLUMN x int")


def test_delete_only_where_granted(orders_svc):
    with pytest.raises(errors.InsufficientPrivilege):
        q(orders_svc, "DELETE FROM orders.orders WHERE id = -1")
    orders_svc.rollback()
    q(orders_svc, "DELETE FROM orders.idempotency_keys WHERE expires_at < now() - interval '100 years'")  # autorisé


def test_service_roles_cannot_connect_to_other_database():
    from common import pg_connect
    with pytest.raises(psycopg.OperationalError):
        pg_connect("orders_svc", dbname="keycloak")
    with pytest.raises(psycopg.OperationalError):
        pg_connect("keycloak", dbname="reloop")


def test_public_has_no_schema_privileges(su):
    for schema in ("public", *SCHEMAS):
        assert q(su, "SELECT has_schema_privilege('public', %s, 'USAGE') OR has_schema_privilege('public', %s, 'CREATE')",
                 (schema, schema)) == [(False,)], schema


# ---------------------------------------------------------------------------------------------
# Règles transverses du modèle
# ---------------------------------------------------------------------------------------------
def test_no_foreign_key_crosses_a_schema(su):
    rows = q(su, """SELECT c.conrelid::regclass::text, c.confrelid::regclass::text
                    FROM pg_constraint c
                    JOIN pg_class a ON a.oid = c.conrelid JOIN pg_class b ON b.oid = c.confrelid
                    WHERE c.contype = 'f' AND a.relnamespace <> b.relnamespace""")
    assert rows == []


def test_all_timestamps_are_timestamptz_and_money_is_bigint(su):
    bad_ts = q(su, """SELECT table_schema, table_name, column_name FROM information_schema.columns
                      WHERE table_schema = ANY(%s) AND data_type = 'timestamp without time zone'
                        AND table_name <> 'flyway_schema_history'  -- table interne de Flyway, hors modèle ReLoop""", (list(SCHEMAS),))
    assert bad_ts == []
    bad_money = q(su, """SELECT table_schema, table_name, column_name, data_type FROM information_schema.columns
                         WHERE table_schema = ANY(%s) AND column_name LIKE '%%\\_cents' AND data_type <> 'bigint'""", (list(SCHEMAS),))
    assert bad_money == []


def test_database_timezone_is_utc(su):
    assert q(su, "SELECT setting FROM pg_settings WHERE name='TimeZone'") == [("UTC",)]
    assert q(su, "SELECT setconfig FROM pg_db_role_setting s JOIN pg_database d ON d.oid=s.setdatabase WHERE d.datname='reloop' AND s.setrole=0") \
        == [(["TimeZone=UTC"],)]


EXPECTED_MIGRATIONS = {"orders": 8, "inventory": 4, "payments": 3}  # inventory : V1 schéma, V2 exemplaires (incrément 5), V3 index du flux gRPC


def test_flyway_history_has_the_expected_applied_migrations_per_schema(su):
    for s in SCHEMAS:
        assert q(su, f"SELECT count(*), bool_and(success) FROM {s}.flyway_schema_history WHERE version IS NOT NULL") == [(EXPECTED_MIGRATIONS.get(s, 1), True)], s


def test_migrations_rerun_is_a_noop():
    """Relance de Flyway sur une base déjà migrée : « up to date », aucune duplication."""
    out = subprocess.run(["docker", "compose", "--profile", "core", "run", "--rm", "--no-deps", "flyway-orders"],
                         cwd=ROOT, capture_output=True, text=True, timeout=180)
    assert out.returncode == 0, out.stderr
    assert "is up to date" in out.stdout + out.stderr


# ---------------------------------------------------------------------------------------------
# Contraintes : quantités, montants, FK internes, unicité
# ---------------------------------------------------------------------------------------------
def test_negative_on_hand_is_rejected(inventory_owner):
    with pytest.raises(errors.CheckViolation):
        q(inventory_owner, "INSERT INTO stock (product_id, warehouse_id, quantity_on_hand) VALUES (990101, 3, -1)")


def test_reserved_cannot_exceed_on_hand(inventory_owner):
    with pytest.raises(errors.CheckViolation):
        q(inventory_owner, "INSERT INTO stock (product_id, warehouse_id, quantity_on_hand, quantity_reserved) VALUES (990102, 3, 1, 2)")


def test_stock_unique_per_product_and_warehouse(inventory_owner):
    pid, wid = q(inventory_owner, "SELECT product_id, warehouse_id FROM stock LIMIT 1")[0]
    with pytest.raises(errors.UniqueViolation):
        q(inventory_owner, "INSERT INTO stock (product_id, warehouse_id, quantity_on_hand) VALUES (%s,%s,1)", (pid, wid))


def test_stock_requires_existing_warehouse(inventory_owner):
    with pytest.raises(errors.ForeignKeyViolation):
        q(inventory_owner, "INSERT INTO stock (product_id, warehouse_id, quantity_on_hand) VALUES (990103, 9999, 1)")


def test_warehouse_capacity_must_be_positive(inventory_owner):
    with pytest.raises(errors.CheckViolation):
        q(inventory_owner, "INSERT INTO warehouses (code, name, location, capacity_units) VALUES ('ZZZ','x','y',0)")


def test_receipt_beyond_warehouse_capacity_is_refused(inventory_owner):
    used, cap = q(inventory_owner, "SELECT used_units, capacity_units FROM warehouse_occupancy WHERE code='LIL'")[0]
    with pytest.raises(errors.CheckViolation):
        q(inventory_owner, "INSERT INTO stock (product_id, warehouse_id, quantity_on_hand) VALUES (990104, 2, %s)", (cap - used + 1,))


def test_order_item_quantity_and_price_checks(orders_owner):
    oid = q(orders_owner, "SELECT id FROM orders LIMIT 1")[0][0]
    for qty, price in [(0, 100), (-1, 100), (10001, 100), (1, -5)]:
        with pytest.raises(errors.CheckViolation):
            q(orders_owner, "INSERT INTO order_items (order_id, product_id, product_sku, product_name, quantity, unit_price_cents) "
                            "VALUES (%s, 999, 'X', 'X', %s, %s)", (oid, qty, price))
        orders_owner.rollback()


def test_order_requires_existing_customer_and_nonnegative_total(orders_owner):
    with pytest.raises(errors.ForeignKeyViolation):
        q(orders_owner, "INSERT INTO orders (customer_id, total_cents) VALUES (999999, 100)")
    orders_owner.rollback()
    cid = q(orders_owner, "SELECT id FROM customers LIMIT 1")[0][0]
    with pytest.raises(errors.CheckViolation):
        q(orders_owner, "INSERT INTO orders (customer_id, total_cents) VALUES (%s, -1)", (cid,))


def test_customer_email_unique_and_normalized(orders_owner):
    email = q(orders_owner, "SELECT email FROM customers LIMIT 1")[0][0]
    with pytest.raises(errors.UniqueViolation):
        q(orders_owner, "INSERT INTO customers (company_name, email) VALUES ('Dup', %s)", (email,))
    orders_owner.rollback()
    with pytest.raises(errors.CheckViolation):
        q(orders_owner, "INSERT INTO customers (company_name, email) VALUES ('Maj', 'Maj@Example.TEST')")


def test_customer_auth_subject_requires_issuer_and_is_unique(orders_owner):
    with pytest.raises(errors.CheckViolation):
        q(orders_owner, "INSERT INTO customers (company_name, email, auth_subject) VALUES ('A','a1@example.test','sub-1')")
    orders_owner.rollback()
    q(orders_owner, "INSERT INTO customers (company_name, email, auth_issuer, auth_subject) VALUES ('A','a2@example.test','iss','sub-9')")
    with pytest.raises(errors.UniqueViolation):
        q(orders_owner, "INSERT INTO customers (company_name, email, auth_issuer, auth_subject) VALUES ('B','b2@example.test','iss','sub-9')")
    orders_owner.rollback()  # rien n'est conservé


def test_order_status_transitions_are_enforced(orders_owner):
    cid = q(orders_owner, "SELECT id FROM customers LIMIT 1")[0][0]
    oid = q(orders_owner, "INSERT INTO orders (customer_id, total_cents) VALUES (%s, 100) RETURNING id", (cid,))[0][0]
    with pytest.raises(errors.CheckViolation, match="transition de statut interdite"):
        q(orders_owner, "UPDATE orders SET status='PAID' WHERE id=%s", (oid,))
    orders_owner.rollback()
    with pytest.raises(errors.CheckViolation):
        q(orders_owner, "INSERT INTO orders (customer_id, total_cents, status) VALUES (%s, 100, 'PAID')", (cid,))
    orders_owner.rollback()
    cid = q(orders_owner, "SELECT id FROM customers LIMIT 1")[0][0]
    oid = q(orders_owner, "INSERT INTO orders (customer_id, total_cents) VALUES (%s, 100) RETURNING id", (cid,))[0][0]
    for status in ("STOCK_RESERVED", "PAYMENT_PENDING", "PAID", "PREPARING"):
        q(orders_owner, "UPDATE orders SET status=%s WHERE id=%s", (status, oid))
    orders_owner.rollback()


def test_unknown_order_status_rejected(orders_owner):
    cid = q(orders_owner, "SELECT id FROM customers LIMIT 1")[0][0]
    with pytest.raises(errors.CheckViolation):
        q(orders_owner, "INSERT INTO orders (customer_id, total_cents, status) VALUES (%s, 1, 'WHATEVER')", (cid,))


def test_one_saga_per_order_and_state_checked(orders_owner):
    oid = q(orders_owner, "SELECT order_id FROM saga_instances LIMIT 1")[0][0]
    with pytest.raises(errors.UniqueViolation):
        q(orders_owner, "INSERT INTO saga_instances (id, order_id, state) VALUES (gen_random_uuid(), %s, 'STARTED')", (oid,))


def test_idempotency_key_is_unique_per_scope_actor_key(orders_svc):
    ins = ("INSERT INTO idempotency_keys (scope, actor, idem_key, request_hash, state, expires_at) "
           "VALUES ('POST /v1/orders','sub-x','k-1', repeat('a',64), 'IN_PROGRESS', now() + interval '1 day')")
    q(orders_svc, ins)
    with pytest.raises(errors.UniqueViolation):
        q(orders_svc, ins)
    orders_svc.rollback()


def test_reservation_constraints(inventory_owner):
    with pytest.raises(errors.CheckViolation):  # ACTIVE sans expiration
        q(inventory_owner, "INSERT INTO reservations (id, order_id, idempotency_ref, status) VALUES (gen_random_uuid(), 424242, 'r-x', 'ACTIVE')")
    inventory_owner.rollback()
    with pytest.raises(errors.UniqueViolation):  # une seule réservation vivante par commande
        q(inventory_owner, "INSERT INTO reservations (id, order_id, idempotency_ref, status, expires_at) VALUES "
                           "(gen_random_uuid(), 424242, 'r-a', 'ACTIVE', now()+interval '5 min'), "
                           "(gen_random_uuid(), 424242, 'r-b', 'ACTIVE', now()+interval '5 min')")
    inventory_owner.rollback()


def test_reservation_item_must_point_to_existing_stock(inventory_owner):
    rid = q(inventory_owner, "SELECT id FROM reservations LIMIT 1")[0][0]
    with pytest.raises(errors.ForeignKeyViolation):
        q(inventory_owner, "INSERT INTO reservation_items (reservation_id, product_id, warehouse_id, quantity) VALUES (%s, 990999, 1, 1)", (rid,))


def test_stock_movement_must_change_something(inventory_owner):
    pid, wid = q(inventory_owner, "SELECT product_id, warehouse_id FROM stock LIMIT 1")[0]
    with pytest.raises(errors.CheckViolation):
        q(inventory_owner, "INSERT INTO stock_movements (product_id, warehouse_id, movement_type, quantity_delta, reserved_delta) "
                           "VALUES (%s,%s,'ADJUSTMENT',0,0)", (pid, wid))


def test_payment_constraints(payments_owner):
    with pytest.raises(errors.CheckViolation):  # montant > 0
        q(payments_owner, "INSERT INTO payments (id, order_id, amount_cents) VALUES (gen_random_uuid(), 777001, 0)")
    payments_owner.rollback()
    with pytest.raises(errors.CheckViolation):  # fournisseur connu seulement (SIMULATED ou STRIPE depuis la migration V3)
        q(payments_owner, "INSERT INTO payments (id, order_id, amount_cents, provider) VALUES (gen_random_uuid(), 777002, 10, 'PAYPAL')")
    payments_owner.rollback()
    with pytest.raises(errors.CheckViolation):  # SUCCEEDED exige une référence
        q(payments_owner, "INSERT INTO payments (id, order_id, amount_cents, status) VALUES (gen_random_uuid(), 777003, 10, 'SUCCEEDED')")
    payments_owner.rollback()


def test_payment_one_per_order_and_one_success_per_payment(payments_owner):
    order_id = q(payments_owner, "SELECT order_id FROM payments LIMIT 1")[0][0]
    with pytest.raises(errors.UniqueViolation):
        q(payments_owner, "INSERT INTO payments (id, order_id, amount_cents) VALUES (gen_random_uuid(), %s, 10)", (order_id,))
    payments_owner.rollback()
    pay_id = q(payments_owner, "SELECT payment_id FROM payment_attempts WHERE status='SUCCEEDED' LIMIT 1")[0][0]
    with pytest.raises(errors.UniqueViolation):  # double paiement impossible
        q(payments_owner, "INSERT INTO payment_attempts (id, payment_id, attempt_no, idem_key, status) VALUES (gen_random_uuid(), %s, 99, 'dup', 'SUCCEEDED')", (pay_id,))
    payments_owner.rollback()
    with pytest.raises(errors.CheckViolation):  # un refus doit porter un motif
        q(payments_owner, "INSERT INTO payment_attempts (id, payment_id, attempt_no, idem_key, status) VALUES (gen_random_uuid(), %s, 98, 'nr', 'DECLINED')", (pay_id,))


def test_payment_retry_flag_only_after_first_attempt(payments_owner):
    pay_id = q(payments_owner, "SELECT id FROM payments LIMIT 1")[0][0]
    with pytest.raises(errors.CheckViolation):
        q(payments_owner, "INSERT INTO payment_attempts (id, payment_id, attempt_no, idem_key, is_business_retry) VALUES (gen_random_uuid(), %s, 1, 'z', TRUE)", (pay_id,))

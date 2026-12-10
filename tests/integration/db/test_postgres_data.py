"""Cohérence des données seedées, concurrence de réservation, partitionnement (vrai PostgreSQL)."""
import threading

import pytest
from psycopg import errors

from common import mongo_client, pg_connect


def q(conn, sql, params=None):
    with conn.cursor() as cur:
        cur.execute(sql, params)
        return cur.fetchall() if cur.description else None


# ---------------------------------------------------------------------------------------------
# Seeds : volumes et cohérence
# ---------------------------------------------------------------------------------------------
def test_seed_volumes(su):
    """Volumes du JEU SYNTHÉTIQUE seulement : la base est partagée avec l'application (commande passée à la main, essai interrompu) ; compter toutes les lignes rendrait
    le test dépendant de ce qui traîne (cause de l'échec observé avec la commande de test n° 113, passée depuis un téléphone hors de toute exécution de test)."""
    assert q(su, "SELECT count(*) FROM orders.customers WHERE is_synthetic") == [(20,)]
    assert q(su, "SELECT count(*) FROM orders.orders WHERE is_synthetic") == [(70,)]
    assert q(su, "SELECT count(*) FROM inventory.warehouses") == [(3,)]
    assert q(su, "SELECT count(DISTINCT product_id) FROM inventory.stock")[0][0] >= 25


def test_seed_is_flagged_synthetic(su):
    """Toute ligne SYNTHÉTIQUE porte la marque ; les lignes non synthétiques (usage réel, essais) sont admises mais jamais comptées comme données de démonstration."""
    assert q(su, "SELECT count(*) FROM orders.orders WHERE is_synthetic AND id > 70") == [(0,)]   # le jeu synthétique occupe les identifiants 1 à 70
    assert q(su, "SELECT bool_and((payload->>'synthetic')::boolean) FROM inventory.outbox_events WHERE (payload->>'synthetic') IS NOT NULL") == [(True,)]


def test_real_orders_never_pose_as_seed(su):
    """Reproduction de l'incohérence de la commande n° 113 : une commande RÉELLE (non synthétique) existante ne doit ni être comptée dans le jeu synthétique
    ni en porter la marque. Si une commande non synthétique est présente (essai manuel ou exécution interrompue), elle est signalée par son identifiant."""
    real = [r[0] for r in q(su, "SELECT id FROM orders.orders WHERE NOT is_synthetic ORDER BY id")]
    synthetic_ids = {r[0] for r in q(su, "SELECT id FROM orders.orders WHERE is_synthetic")}
    assert not synthetic_ids & set(real)
    assert all(i > 70 for i in real), f"commande non synthétique dans la plage du jeu synthétique : {real}"


def test_order_total_equals_sum_of_lines(su):
    assert q(su, """SELECT count(*) FROM orders.orders o
                    WHERE o.total_cents <> (SELECT sum(line_total_cents) FROM orders.order_items i WHERE i.order_id = o.id)""") == [(0,)]


def test_stock_equals_sum_of_movements(su):
    """Les mouvements sont des deltas : leur somme redonne le stock (on ne somme jamais des instantanés)."""
    bad = q(su, """SELECT s.product_id, s.warehouse_id FROM inventory.stock s
                   LEFT JOIN (SELECT product_id, warehouse_id, sum(quantity_delta) d, sum(reserved_delta) r
                              FROM inventory.stock_movements GROUP BY 1,2) m USING (product_id, warehouse_id)
                   WHERE s.quantity_on_hand <> COALESCE(m.d,0) OR s.quantity_reserved <> COALESCE(m.r,0)""")
    assert bad == []


def test_reserved_equals_live_reservations(su):
    bad = q(su, """SELECT s.product_id, s.warehouse_id FROM inventory.stock s
                   LEFT JOIN (SELECT ri.product_id, ri.warehouse_id, sum(ri.quantity) q
                              FROM inventory.reservation_items ri JOIN inventory.reservations r ON r.id = ri.reservation_id
                              WHERE r.status IN ('ACTIVE','CONFIRMED') GROUP BY 1,2) l USING (product_id, warehouse_id)
                   WHERE s.quantity_reserved <> COALESCE(l.q, 0)""")
    assert bad == []


def test_available_is_a_single_derived_quantity(su):
    assert q(su, "SELECT count(*) FROM information_schema.columns WHERE table_schema='inventory' "
                 "AND table_name='stock' AND column_name ILIKE '%avail%'") == [(0,)]
    assert q(su, "SELECT bool_and(quantity_available = quantity_on_hand - quantity_reserved) FROM inventory.stock_availability") == [(True,)]


def test_paid_orders_have_succeeded_payment_and_failed_ones_a_declined_payment(su):
    assert q(su, """SELECT count(*) FROM orders.orders o
                    WHERE o.status IN ('PAID','PREPARING','SHIPPED','DELIVERED')
                      AND NOT EXISTS (SELECT 1 FROM payments.payments p WHERE p.order_id = o.id AND p.status='SUCCEEDED' AND p.amount_cents = o.total_cents)""") == [(0,)]
    assert q(su, """SELECT count(*) FROM orders.orders o
                    WHERE o.status = 'PAYMENT_FAILED'
                      AND NOT EXISTS (SELECT 1 FROM payments.payments p WHERE p.order_id = o.id AND p.status='DECLINED')""") == [(0,)]


def test_failed_orders_have_released_reservations(su):
    assert q(su, """SELECT count(*) FROM orders.orders o JOIN inventory.reservations r ON r.order_id = o.id
                    WHERE o.status IN ('PAYMENT_FAILED','CANCELLED') AND r.status IN ('ACTIVE','CONFIRMED','CONSUMED')""") == [(0,)]


def test_explicit_payment_retry_is_identified(su):
    assert q(su, "SELECT count(*) FROM payments.payment_attempts WHERE is_business_retry") [0][0] >= 1


def test_order_history_ends_at_current_status(su):
    assert q(su, """SELECT count(*) FROM orders.orders o
                    WHERE o.status <> (SELECT to_status FROM orders.order_status_history h WHERE h.order_id=o.id ORDER BY changed_at DESC, id DESC LIMIT 1)""") == [(0,)]


def test_product_ids_are_consistent_between_postgres_and_mongo(su):
    client = mongo_client("catalog_owner")
    try:
        mongo_ids = {d["product_id"] for d in client["reloop_catalog"].catalog.find({}, {"product_id": 1})}
    finally:
        client.close()
    pg_ids = {r[0] for r in q(su, "SELECT product_id FROM orders.order_items UNION SELECT product_id FROM inventory.stock")}
    assert pg_ids <= mongo_ids, f"références PostgreSQL absentes du catalogue : {pg_ids - mongo_ids}"


def test_warehouse_fill_rates_cover_normal_and_saturation(su):
    rows = {code: (rate, status) for code, rate, status in q(su, "SELECT code, fill_rate_pct, status FROM inventory.warehouse_occupancy")}
    assert rows["LIL"][1] == "SATURATION_PROCHE" and rows["LIL"][0] > 90
    assert rows["LYO"][1] == "NORMAL" and rows["MRS"][1] == "NORMAL"


def test_low_stock_references_exist(su):
    assert q(su, "SELECT count(*) FROM inventory.stock_availability WHERE is_low")[0][0] >= 3


def test_seed_events_have_unique_ids_and_a_consistent_publication_state(su):
    """Le relais (profil `data`) marque les événements publiés : on vérifie l'unicité des identifiants et la cohérence de l'état,
    pas un nombre d'événements « en attente » (il dépend de l'exécution du relais)."""
    for schema in ("orders", "inventory", "payments"):
        total, pending, distinct = q(su, f"SELECT count(*), count(*) FILTER (WHERE published_at IS NULL), count(DISTINCT event_id) FROM {schema}.outbox_events")[0]
        assert total == distinct > 0 and 0 <= pending <= total
        # un événement publié a été tenté au moins une fois
        assert q(su, f"SELECT count(*) FROM {schema}.outbox_events WHERE published_at IS NOT NULL AND publish_attempts < 1")[0][0] == 0


# ---------------------------------------------------------------------------------------------
# Concurrence : dernière pièce
# ---------------------------------------------------------------------------------------------
PID = 990201


@pytest.fixture()
def last_piece():
    owner = pg_connect("inventory_owner", autocommit=True)
    q(owner, "INSERT INTO stock (product_id, warehouse_id, quantity_on_hand) VALUES (%s, 3, 1)", (PID,))
    yield
    q(owner, "DELETE FROM stock WHERE product_id = %s", (PID,))
    owner.close()


def _race(sql):
    results, barrier = [], threading.Barrier(2)

    def worker():
        with pg_connect("inventory_svc") as conn:
            barrier.wait()
            try:
                with conn.cursor() as cur:
                    cur.execute(sql, (PID,))
                    results.append(("ok", cur.rowcount))
                conn.commit()
            except errors.CheckViolation:
                conn.rollback()
                results.append(("check", 0))

    ts = [threading.Thread(target=worker) for _ in range(2)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    return results


def test_last_piece_conditional_update_allows_exactly_one_reservation(last_piece):
    res = _race("UPDATE stock SET quantity_reserved = quantity_reserved + 1 "
                "WHERE product_id = %s AND warehouse_id = 3 AND quantity_on_hand - quantity_reserved >= 1")
    assert sorted(res) == [("ok", 0), ("ok", 1)]
    with pg_connect("inventory_svc") as c:
        assert q(c, "SELECT quantity_reserved FROM stock WHERE product_id=%s", (PID,)) == [(1,)]


def test_last_piece_unconditional_update_is_stopped_by_check_constraint(last_piece):
    """Filet de sécurité : même une requête naïve ne peut pas sur-réserver."""
    res = _race("UPDATE stock SET quantity_reserved = quantity_reserved + 1 WHERE product_id = %s AND warehouse_id = 3")
    assert sorted(r[0] for r in res) == ["check", "ok"]
    with pg_connect("inventory_svc") as c:
        assert q(c, "SELECT quantity_reserved FROM stock WHERE product_id=%s", (PID,)) == [(1,)]


# ---------------------------------------------------------------------------------------------
# Partitionnement : stock_movements (table la plus volumineuse), élagage par période
# ---------------------------------------------------------------------------------------------
def test_stock_movements_is_partitioned_by_month_with_default(su):
    parts = [r[0] for r in q(su, "SELECT c.relname FROM pg_inherits i JOIN pg_class c ON c.oid=i.inhrelid "
                                 "WHERE i.inhparent='inventory.stock_movements'::regclass ORDER BY 1")]
    assert "stock_movements_y2026m09" in parts and "stock_movements_y2026m10" in parts and "stock_movements_default" in parts
    assert q(su, "SELECT count(*) FROM inventory.stock_movements_default") == [(0,)], "aucune ligne ne doit tomber en partition par défaut"


def test_partition_pruning_on_period_query(su):
    plan = "\n".join(r[0] for r in q(su, """EXPLAIN SELECT count(*) FROM inventory.stock_movements
                                            WHERE occurred_at >= '2026-10-01+00' AND occurred_at < '2026-11-01+00'"""))
    assert "stock_movements_y2026m10" in plan
    assert "stock_movements_y2026m09" not in plan and "stock_movements_y2026m11" not in plan, plan


def test_orders_keys_are_not_broken_by_partitioning(su):
    """Choix assumé : orders reste non partitionnée (PK simple, FK depuis order_items)."""
    assert q(su, "SELECT relkind FROM pg_class WHERE oid='orders.orders'::regclass") == [("r",)]


def test_demo_customers_are_linked_to_keycloak_subjects_not_emails(su):
    rows = q(su, "SELECT id, auth_subject, auth_issuer FROM orders.customers WHERE auth_subject IS NOT NULL ORDER BY id")
    assert [(r[0], r[1]) for r in rows] == [(1, "00000000-0000-4000-8000-0000000000c1"), (2, "00000000-0000-4000-8000-0000000000c2")]
    assert all(r[2].endswith("/realms/reloop") for r in rows)

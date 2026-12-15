#!/usr/bin/env python3
"""Gonfle la base de la pile ISOLÉE `reloop-iso` avec des données FICTIVES de volume réaliste (jamais la pile de travail `reloop-market`).

    python scripts/iso_env.py scripts/iso_load.py [--orders 60000] [--movements 500000]

Garde-fous : refuse de s'exécuter si le port PostgreSQL n'est pas celui de la pile isolée (45432) ; toutes les lignes sont marquées synthétiques (e-mails en
`@example.test`, `is_synthetic` quand la colonne existe). Le chargement se fait en superutilisateur de la pile ISOLÉE avec `session_replication_role = replica`
(déclencheurs et clés étrangères suspendus pendant l'insertion en masse : les CHECK restent appliqués) puis `ANALYZE`.
Distribution : clients très inégaux (quelques gros clients), produits populaires, statuts réalistes, dates réparties sur ~150 jours, mouvements sur les
partitions mensuelles. Graine fixe : deux exécutions donnent le même volume.
"""
from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

import psycopg

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "Backend" / "data" / "database"))
from common import pg_superuser  # noqa: E402

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def step(cur, label: str, sql: str, params=None) -> int:
    t = time.time()
    cur.execute(sql, params)
    n = cur.rowcount
    print(f"[charge] {label} : {n} lignes en {time.time() - t:.1f} s", flush=True)
    return n


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--orders", type=int, default=60000)
    ap.add_argument("--movements", type=int, default=500000)
    ap.add_argument("--customers", type=int, default=3000)
    a = ap.parse_args()
    if os.environ.get("POSTGRES_PORT") != "45432":
        raise SystemExit("refusé : ce script ne vise que la pile isolée (POSTGRES_PORT=45432) ; passer par scripts/iso_env.py")
    with pg_superuser() as con:
        con.autocommit = False
        cur = con.cursor()
        cur.execute("SELECT setseed(0.42)")
        cur.execute("SET session_replication_role = replica")
        cur.execute("SET search_path = orders, inventory, payments, public")

        # ---- orders : clients, livreurs
        c0 = step(cur, "customers", """
            INSERT INTO orders.customers (company_name, contact_name, email, phone, address_line1, postal_code, city, country_code, is_synthetic)
            SELECT 'Atelier synthétique ' || g, 'Contact ' || g, 'synthetic-' || g || '@example.test', '0100000000', g || ' rue Fictive',
                   (ARRAY['75','92','93','94','13','69','33','31','59','44'])[1 + (g %% 10)] || lpad((g %% 20)::text, 3, '0'), 'Ville ' || (g %% 40), 'FR', TRUE
            FROM generate_series(1, %s) g""", (a.customers,))
        step(cur, "couriers", """
            INSERT INTO orders.couriers (display_name, phone, zones, capacity, active, available, is_synthetic)
            SELECT 'Livreur synthétique ' || g, '0600000000', ARRAY[(ARRAY['75','92','93','94','13','69','33','31','59','44'])[1 + (g % 10)],
                   (ARRAY['75','92','93','94','13','69','33','31','59','44'])[1 + ((g + 3) % 10)]], 5, TRUE, (g % 3 <> 0), TRUE
            FROM generate_series(1, 60) g""")
        cur.execute("SELECT min(id), max(id) FROM orders.customers WHERE email LIKE 'synthetic-%@example.test'")
        cmin, cmax = cur.fetchone()
        cur.execute("SELECT coalesce(max(id), 0) FROM orders.orders")
        lo = cur.fetchone()[0]

        # ---- orders : commandes (clients très inégaux : puissance 3), statuts réalistes, ~150 jours
        cur.execute("""
            CREATE TEMP TABLE tmp_orders AS
            SELECT n,
                   %(cmin)s + floor((%(span)s) * power(random(), 3))::bigint AS customer_id,
                   (ARRAY['DELIVERED','DELIVERED','DELIVERED','DELIVERED','DELIVERED','DELIVERED','SHIPPED','PREPARING','PAID','PAID','CANCELLED','PAYMENT_FAILED'])[1 + floor(random() * 12)::int] AS status,
                   now() - (random() * interval '150 days') AS created_at
            FROM generate_series(1, %(n)s) n""", {"cmin": cmin, "span": cmax - cmin + 1, "n": a.orders})
        step(cur, "orders", """
            INSERT INTO orders.orders (customer_id, status, total_cents, currency, is_synthetic, created_at, updated_at)
            SELECT customer_id, status, 0, 'EUR', TRUE, created_at, created_at + interval '1 hour' FROM tmp_orders ORDER BY n""")
        # lignes : 1 à 4 produits par commande, produits populaires (puissance 2), prix 50 à 500 EUR
        step(cur, "order_items", """
            INSERT INTO orders.order_items (order_id, product_id, product_sku, product_name, quantity, unit_price_cents, discount_percent, list_unit_price_cents)
            SELECT DISTINCT ON (o.n, p.product) %(lo)s + o.n, p.product, 'SKU-' || p.product, 'Produit synthétique ' || p.product, 1 + floor(random() * 5)::int,
                   p.price, 0, p.price
            FROM tmp_orders o
            CROSS JOIN LATERAL (SELECT 1001 + floor(50 * power(random(), 2))::int AS product, (5000 + floor(random() * 45000))::bigint AS price
                                FROM generate_series(1, 1 + (o.n %% 4))) p
            ORDER BY o.n, p.product""", {"lo": lo})
        step(cur, "orders.total_cents", """
            UPDATE orders.orders o SET total_cents = s.total FROM (SELECT order_id, sum(line_total_cents) total FROM orders.order_items WHERE order_id > %s GROUP BY order_id) s
            WHERE o.id = s.order_id""", (lo,))
        step(cur, "order_status_history", """
            INSERT INTO orders.order_status_history (order_id, from_status, to_status, changed_at, actor)
            SELECT o.id, NULL, 'PENDING', o.created_at, 'synthetic' FROM orders.orders o WHERE o.id > %(lo)s
            UNION ALL SELECT o.id, 'PENDING', o.status, o.created_at + interval '1 hour', 'synthetic' FROM orders.orders o WHERE o.id > %(lo)s AND o.status <> 'PENDING'""", {"lo": lo})
        step(cur, "saga_instances", """
            INSERT INTO orders.saga_instances (id, order_id, state, steps_completed, reservation_id, payment_id)
            SELECT gen_random_uuid(), o.id, CASE WHEN o.status IN ('PAYMENT_FAILED') THEN 'COMPENSATED' WHEN o.status = 'CANCELLED' THEN 'FAILED' ELSE 'COMPLETED' END,
                   '["STOCK_RESERVED"]'::jsonb, gen_random_uuid(), gen_random_uuid() FROM orders.orders o WHERE o.id > %s""", (lo,))
        # envois : commandes payées ; état selon la commande ; un livreur pour ~80 % des envois en cours
        step(cur, "shipments", """
            INSERT INTO orders.shipments (order_id, ticket_number, status, issued_at, courier_id, ready_at, assigned_at, picked_up_at, delivered_at)
            SELECT o.id, 'LIV-' || to_char(o.created_at, 'YYYYMMDD') || '-' || lpad(upper(to_hex(o.id)), 6, '0'),
                   CASE o.status WHEN 'DELIVERED' THEN 'DELIVERED' WHEN 'SHIPPED' THEN 'PICKED_UP' WHEN 'PREPARING' THEN (CASE WHEN o.id %% 3 = 0 THEN 'ASSIGNED' ELSE 'READY' END) ELSE 'TICKET_ISSUED' END,
                   o.created_at + interval '1 hour',
                   CASE WHEN o.status IN ('DELIVERED','SHIPPED') OR (o.status = 'PREPARING' AND o.id %% 3 = 0) THEN c.id END,
                   CASE WHEN o.status IN ('DELIVERED','SHIPPED','PREPARING') THEN o.created_at + interval '2 hours' END,
                   CASE WHEN o.status IN ('DELIVERED','SHIPPED') OR (o.status = 'PREPARING' AND o.id %% 3 = 0) THEN o.created_at + interval '3 hours' END,
                   CASE WHEN o.status IN ('DELIVERED','SHIPPED') THEN o.created_at + interval '1 day' END,
                   CASE WHEN o.status = 'DELIVERED' THEN o.created_at + interval '2 days' END
            FROM orders.orders o JOIN LATERAL (SELECT id FROM orders.couriers WHERE display_name LIKE 'Livreur synthétique %%' ORDER BY id OFFSET (o.id %% 60) LIMIT 1) c ON TRUE
            WHERE o.id > %s AND o.status IN ('PAID','PREPARING','SHIPPED','DELIVERED')""", (lo,))
        step(cur, "shipment_lines", """
            INSERT INTO orders.shipment_lines (shipment_id, order_item_id, quantity, delivered_quantity)
            SELECT s.id, i.id, i.quantity, CASE WHEN s.status = 'DELIVERED' THEN i.quantity ELSE 0 END
            FROM orders.shipments s JOIN orders.order_items i ON i.order_id = s.order_id WHERE s.order_id > %s""", (lo,))
        step(cur, "shipment_events", """
            INSERT INTO orders.shipment_events (shipment_id, event_type, from_status, to_status, actor, actor_role, occurred_at)
            SELECT s.id, 'READY', 'TICKET_ISSUED', 'READY', 'synthetic', 'logistics', s.ready_at FROM orders.shipments s WHERE s.order_id > %s AND s.ready_at IS NOT NULL
            UNION ALL SELECT s.id, 'PICKED_UP', 'ASSIGNED', 'PICKED_UP', 'synthetic', 'courier', s.picked_up_at FROM orders.shipments s WHERE s.order_id > %s AND s.picked_up_at IS NOT NULL
            UNION ALL SELECT s.id, 'DELIVERED', 'IN_DELIVERY', 'DELIVERED', 'synthetic', 'courier', s.delivered_at FROM orders.shipments s WHERE s.order_id > %s AND s.delivered_at IS NOT NULL""", (lo, lo, lo))

        # ---- payments
        step(cur, "payments", """
            INSERT INTO payments.payments (id, order_id, amount_cents, currency, status, provider, provider_reference, created_at, updated_at)
            SELECT gen_random_uuid(), o.id, GREATEST(o.total_cents, 1), 'EUR', CASE WHEN o.status = 'PAYMENT_FAILED' THEN 'DECLINED' ELSE 'SUCCEEDED' END, 'SIMULATED',
                   CASE WHEN o.status = 'PAYMENT_FAILED' THEN NULL ELSE 'SIM-' || lpad(o.id::text, 8, '0') END, o.created_at, o.created_at
            FROM orders.orders o WHERE o.id > %s AND o.status NOT IN ('CANCELLED') AND NOT EXISTS (SELECT 1 FROM payments.payments p WHERE p.order_id = o.id)""", (lo,))
        step(cur, "payment_attempts", """
            INSERT INTO payments.payment_attempts (id, payment_id, attempt_no, idem_key, status, provider_reference, decline_reason, requested_at, completed_at)
            SELECT gen_random_uuid(), p.id, 1, 'order-' || p.order_id || '-pay-1', p.status, p.provider_reference, CASE WHEN p.status = 'DECLINED' THEN 'SIMULATED_DECLINE' END, p.created_at, p.created_at
            FROM payments.payments p WHERE p.order_id > %s""", (lo,))

        # ---- inventory : mouvements (partitions mensuelles), réservations, exemplaires
        cur.execute("CREATE TEMP TABLE tmp_pairs AS SELECT row_number() OVER (ORDER BY product_id, warehouse_id) AS k, product_id, warehouse_id FROM inventory.stock")
        cur.execute("SELECT count(*) FROM tmp_pairs")
        pairs = cur.fetchone()[0]
        step(cur, "stock_movements", """
            INSERT INTO inventory.stock_movements (product_id, warehouse_id, movement_type, quantity_delta, reserved_delta, reference, occurred_at)
            SELECT p.product_id, p.warehouse_id, t.type, t.qd, t.rd, 'synthetic-' || g, timestamptz '2026-08-15' + (random() * (now() - timestamptz '2026-08-15'))
            FROM generate_series(1, %(n)s) g
            JOIN tmp_pairs p ON p.k = 1 + (g * 7 %% %(pairs)s)
            CROSS JOIN LATERAL (SELECT * FROM (VALUES ('RECEIPT', 5, 0), ('RESERVE', 0, 2), ('RELEASE', 0, -2), ('CONSUME', -1, -1), ('ADJUSTMENT', 1, 0)) v(type, qd, rd) OFFSET (g %% 5) LIMIT 1) t""",
             {"n": a.movements, "pairs": pairs})
        step(cur, "reservations", """
            INSERT INTO inventory.reservations (id, order_id, idempotency_ref, status, expires_at, confirmed_at, consumed_at, released_at, release_reason, created_at, updated_at)
            SELECT gen_random_uuid(), o.id, 'synthetic-order-' || o.id, CASE o.status WHEN 'DELIVERED' THEN 'CONSUMED' WHEN 'SHIPPED' THEN 'CONSUMED' WHEN 'CANCELLED' THEN 'RELEASED' WHEN 'PAYMENT_FAILED' THEN 'RELEASED' ELSE 'CONFIRMED' END,
                   o.created_at + interval '30 minutes', o.created_at + interval '1 hour', CASE WHEN o.status IN ('DELIVERED','SHIPPED') THEN o.created_at + interval '1 day' END,
                   CASE WHEN o.status IN ('CANCELLED','PAYMENT_FAILED') THEN o.created_at + interval '1 hour' END, CASE WHEN o.status IN ('CANCELLED','PAYMENT_FAILED') THEN 'SYNTHETIC' END, o.created_at, o.created_at
            FROM orders.orders o WHERE o.id > %s""", (lo,))
        step(cur, "reservation_items", """
            INSERT INTO inventory.reservation_items (reservation_id, product_id, warehouse_id, quantity)
            SELECT DISTINCT ON (r.id, i.product_id) r.id, i.product_id, p.warehouse_id, i.quantity
            FROM inventory.reservations r JOIN orders.order_items i ON i.order_id = r.order_id
            JOIN LATERAL (SELECT warehouse_id FROM tmp_pairs WHERE product_id = i.product_id ORDER BY warehouse_id LIMIT 1) p ON TRUE
            WHERE r.order_id > %s""", (lo,))
        step(cur, "units", """
            INSERT INTO inventory.units (id, product_id, warehouse_id, serial_number, status, grade, origin, installed_on, received_at, certified_at, installed_at)
            SELECT gen_random_uuid(), p.product_id, p.warehouse_id, 'SYN-' || g, st.s, CASE WHEN st.s IN ('IN_STOCK','INSTALLED') THEN (ARRAY['A','B','C'])[1 + (g %% 3)] END, 'synthétique',
                   CASE WHEN st.s = 'INSTALLED' THEN 'Machine synthétique' END, now() - (random() * interval '120 days'),
                   CASE WHEN st.s IN ('IN_STOCK','INSTALLED') THEN now() - (random() * interval '100 days') END, CASE WHEN st.s = 'INSTALLED' THEN now() - (random() * interval '50 days') END
            FROM generate_series(1, 5000) g JOIN tmp_pairs p ON p.k = 1 + (g %% %(pairs)s)
            CROSS JOIN LATERAL (SELECT (ARRAY['IN_STOCK','IN_STOCK','IN_STOCK','PENDING_QC','REJECTED','INSTALLED'])[1 + (g %% 6)] AS s) st""", {"pairs": pairs})
        con.commit()
        cur.execute("SET session_replication_role = origin")
        for sch, tables in (("orders", "customers couriers orders order_items order_status_history saga_instances shipments shipment_lines shipment_events"),
                            ("payments", "payments payment_attempts"),
                            ("inventory", "stock_movements reservations reservation_items units")):
            for t in tables.split():
                cur.execute(f"ANALYZE {sch}.{t}")
        con.commit()
        for q in ("select count(*) from orders.orders", "select count(*) from orders.order_items", "select count(*) from orders.shipments", "select count(*) from payments.payments",
                  "select count(*) from inventory.stock_movements", "select count(*) from inventory.reservations", "select count(*) from inventory.units"):
            cur.execute(q)
            print(f"[charge] {q.split('from ')[1]} = {cur.fetchone()[0]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

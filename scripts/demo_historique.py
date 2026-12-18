#!/usr/bin/env python3
"""Historique SIMULÉ sur les 5 dernières semaines pour les courbes du tableau de bord (commandes et chiffre d'affaires par jour, avec des hausses et des baisses).

Pourquoi : les commandes de démonstration d'origine datent de septembre-octobre et les commandes des tests du jour s'entassent aujourd'hui : la courbe était plate puis un pic.
Ce script, rejouable sans doublon (marqueur `demo-historique`), fait deux choses dans le schéma `orders` (propriétaire `orders_owner`, comme le chargement des données de démonstration) :
  1. REDATE les commandes de test du jour qui n'ont ni livraison ni lien de démonstration en les répartissant sur 34 jours (même décalage pour leur historique d'états) ;
  2. AJOUTE des commandes SYNTHÉTIQUES (`is_synthetic`) avec leur parcours d'états complet (payées, préparées, expédiées, livrées, quelques refus et annulations), jour par jour.
Aucun paiement réel, aucun stock touché (schémas `payments` et `inventory` inchangés) : ce sont des données d'affichage pour la démonstration, clairement marquées synthétiques.

    .venv/Scripts/python scripts/demo_historique.py          # applique (ajoute ~350 commandes synthétiques et redate les commandes de test)
    .venv/Scripts/python scripts/demo_historique.py --retirer   # retire les commandes ajoutées par ce script (les commandes redatées restent redatées)
"""
from __future__ import annotations

import argparse
import json
import random
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "Backend" / "data" / "database"))
from common import pg_connect  # noqa: E402

MARK = "demo-historique"
DAYS = 34
rng = random.Random(20261218)


def day_weights() -> list[float]:
    """Poids de chaque jour (0 = hier) : semaine plus forte que le week-end, une promotion il y a 12 jours, un creux il y a 20 jours, une tendance à la hausse."""
    now = datetime.now(timezone.utc)
    out = []
    for d in range(1, DAYS + 1):
        day = now - timedelta(days=d)
        w = 1.0 if day.weekday() < 5 else 0.45
        w *= 0.7 + 0.5 * (1 - d / DAYS)                    # tendance : plus d'activité récemment
        w *= {12: 2.4, 11: 1.7, 20: 0.35, 27: 1.5}.get(d, 1.0)
        w *= 0.8 + 0.4 * rng.random()
        out.append(w)
    return out


def random_moment(weights: list[float]) -> datetime:
    d = rng.choices(range(1, DAYS + 1), weights)[0]
    hour = rng.choices(range(8, 21), [2, 4, 6, 6, 5, 4, 5, 6, 6, 5, 4, 2, 1])[0]
    return (datetime.now(timezone.utc) - timedelta(days=d)).replace(hour=hour, minute=rng.randint(0, 59), second=rng.randint(0, 59), microsecond=0)


def move_test_orders(cur, weights) -> int:
    cur.execute("""SELECT o.id, o.created_at, o.updated_at FROM orders o
                   WHERE NOT o.is_synthetic AND o.created_at::date = current_date AND o.id < (SELECT max(id) - 25 FROM orders)
                     AND NOT EXISTS (SELECT 1 FROM shipments s WHERE s.order_id = o.id)
                     AND NOT EXISTS (SELECT 1 FROM order_status_history h WHERE h.order_id = o.id AND h.actor = %s)""", (MARK,))
    rows = cur.fetchall()
    for oid, created, updated in rows:
        new = random_moment(weights)
        delta = new - created
        cur.execute("UPDATE orders SET created_at = %s, updated_at = %s WHERE id = %s", (new, updated + delta, oid))
        cur.execute("UPDATE order_status_history SET changed_at = changed_at + %s WHERE order_id = %s", (delta, oid))
        cur.execute("UPDATE saga_instances SET created_at = created_at + %s, updated_at = updated_at + %s WHERE order_id = %s", (delta, delta, oid))
    return len(rows)


CHAIN_OK = ["STOCK_RESERVED", "PAYMENT_PENDING", "PAID", "PREPARING", "SHIPPED", "DELIVERED"]


def path_for(age_days: float) -> list[str]:
    r = rng.random()
    if r < 0.07:
        return ["STOCK_RESERVED", "PAYMENT_PENDING", "COMPENSATION_PENDING", "PAYMENT_FAILED"]
    if r < 0.12:
        return ["STOCK_RESERVED", "COMPENSATION_PENDING", "CANCELLED"]
    stop = 6 if age_days > 5 else (5 if age_days > 3 else (4 if age_days > 1.5 else 3))
    return CHAIN_OK[:stop]


def add_orders(cur, n: int, weights) -> int:
    cur.execute("SELECT DISTINCT ON (product_id) product_id, product_sku, product_name, unit_price_cents FROM order_items WHERE unit_price_cents > 0 ORDER BY product_id, id DESC LIMIT 40")
    products = cur.fetchall()
    cur.execute("SELECT id FROM customers WHERE id <= 20 ORDER BY id")
    customers = [r[0] for r in cur.fetchall()]
    now = datetime.now(timezone.utc)
    made = 0
    for _ in range(n):
        created = random_moment(weights)
        lines = rng.sample(products, rng.randint(1, 3))
        qty = [rng.randint(1, 3) for _ in lines]
        total = sum(q * l[3] for q, l in zip(qty, lines))
        cur.execute("INSERT INTO orders (customer_id, status, total_cents, currency, is_synthetic, created_at, updated_at) VALUES (%s,'PENDING',%s,'EUR',TRUE,%s,%s) RETURNING id",
                    (rng.choice(customers), total, created, created))
        oid = cur.fetchone()[0]
        for q, l in zip(qty, lines):
            cur.execute("INSERT INTO order_items (order_id, product_id, product_sku, product_name, quantity, unit_price_cents) VALUES (%s,%s,%s,%s,%s,%s)", (oid, l[0], l[1], l[2], q, l[3]))
        cur.execute("INSERT INTO order_status_history (order_id, from_status, to_status, changed_at, actor, correlation_id) VALUES (%s,NULL,'PENDING',%s,%s,%s)", (oid, created, MARK, f"{MARK}-{oid}"))
        t, prev = created, "PENDING"
        for step in path_for((now - created).total_seconds() / 86400):
            t = t + timedelta(minutes=1) if step in ("STOCK_RESERVED", "PAYMENT_PENDING", "PAID", "COMPENSATION_PENDING") else t + timedelta(hours=rng.randint(6, 30))
            if t > now:
                break
            cur.execute("UPDATE orders SET status = %s, updated_at = %s WHERE id = %s", (step, t, oid))
            cur.execute("INSERT INTO order_status_history (order_id, from_status, to_status, changed_at, actor, correlation_id) VALUES (%s,%s,%s,%s,%s,%s)", (oid, prev, step, t, MARK, f"{MARK}-{oid}"))
            prev = step
        cur.execute("INSERT INTO saga_instances (id, order_id, state, steps_completed, created_at, updated_at) VALUES (gen_random_uuid(), %s,%s,%s,%s,%s)",
                    (oid, "COMPENSATED" if prev in ("CANCELLED", "PAYMENT_FAILED") else "COMPLETED", json.dumps([]), created, t))
        made += 1
    return made


def ensure_payments() -> int:
    """Un paiement réussi (ou refusé) SIMULÉ par commande synthétique payée (ou refusée) : l'audit de la base exige qu'une commande payée ait son paiement. Rejouable : n'ajoute que les manquants."""
    with pg_connect("orders_owner") as conn, conn.cursor() as cur:
        cur.execute("""SELECT DISTINCT o.id, o.total_cents, o.status, o.created_at FROM orders o JOIN order_status_history h ON h.order_id = o.id AND h.actor = %s
                       WHERE o.status IN ('PAID','PREPARING','SHIPPED','DELIVERED','PAYMENT_FAILED')""", (MARK,))
        rows = cur.fetchall()
    made = 0
    with pg_connect("payments_owner") as conn, conn.cursor() as cur:
        cur.execute("SELECT order_id FROM payments WHERE order_id = ANY(%s)", ([r[0] for r in rows],))
        have = {r[0] for r in cur.fetchall()}
        for oid, total, status, created in rows:
            if oid in have:
                continue
            ok = status != "PAYMENT_FAILED"
            pid = uuid.uuid4()
            done = created + timedelta(minutes=2)
            cur.execute("INSERT INTO payments (id, order_id, amount_cents, currency, status, provider_reference, created_at, updated_at) VALUES (%s,%s,%s,'EUR',%s,%s,%s,%s)",
                        (pid, oid, total, "SUCCEEDED" if ok else "DECLINED", f"SIM-H{oid:06d}" if ok else None, created, done))
            cur.execute("""INSERT INTO payment_attempts (id, payment_id, attempt_no, idem_key, is_business_retry, status, provider_reference, decline_reason, requested_at, completed_at)
                           VALUES (%s,%s,1,%s,FALSE,%s,%s,%s,%s,%s)""", (uuid.uuid4(), pid, f"{MARK}-{oid}", "SUCCEEDED" if ok else "DECLINED", f"SIM-H{oid:06d}" if ok else None,
                                                                         None if ok else "CARD_REFUSED_SIMULATED", created, done))
            made += 1
        conn.commit()
    return made


def remove(cur) -> int:
    cur.execute("SELECT DISTINCT order_id FROM order_status_history WHERE actor = %s", (MARK,))
    ids = [r[0] for r in cur.fetchall()]
    with pg_connect("payments_owner") as pconn, pconn.cursor() as pcur:
        pcur.execute("DELETE FROM payment_attempts WHERE payment_id IN (SELECT id FROM payments WHERE order_id = ANY(%s))", (ids,))
        pcur.execute("DELETE FROM payments WHERE order_id = ANY(%s)", (ids,))
        pconn.commit()
    for table in ("saga_instances", "order_status_history", "order_items"):
        cur.execute(f"DELETE FROM {table} WHERE order_id = ANY(%s)", (ids,))
    cur.execute("DELETE FROM orders WHERE id = ANY(%s) AND is_synthetic", (ids,))
    return len(ids)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--retirer", action="store_true")
    ap.add_argument("--commandes", type=int, default=350)
    a = ap.parse_args()
    with pg_connect("orders_owner") as conn, conn.cursor() as cur:
        if a.retirer:
            print(f"{remove(cur)} commande(s) synthétique(s) retirée(s)")
        else:
            cur.execute("SELECT count(*) FROM order_status_history WHERE actor = %s", (MARK,))
            if cur.fetchone()[0]:
                conn.commit()
                print("l'historique simulé est déjà présent (--retirer pour le refaire) ; vérification des paiements simulés :")
                print(f"{ensure_payments()} paiement(s) simulé(s) ajouté(s)")
                return 0
            weights = day_weights()
            print(f"{move_test_orders(cur, weights)} commande(s) de test redatée(s) sur {DAYS} jours")
            print(f"{add_orders(cur, a.commandes, weights)} commande(s) synthétique(s) ajoutée(s)")
        conn.commit()
    if not a.retirer:
        print(f"{ensure_payments()} paiement(s) simulé(s) ajouté(s) pour les commandes synthétiques")
    return 0


if __name__ == "__main__":
    sys.exit(main())

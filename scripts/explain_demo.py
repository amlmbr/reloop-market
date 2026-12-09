#!/usr/bin/env python3
"""Démonstration EXPLAIN (volet 1) : index et partitionnement, PostgreSQL et MongoDB.

Travaille sur des tables/collections JETABLES (`explain_demo_*`) créées puis supprimées : aucune donnée métier
n'est lue ni modifiée. Les durées sont celles mesurées sur CETTE machine, enregistrées dans docs/evidence/ ; ce ne sont
pas des performances de référence.

    .venv/Scripts/python scripts/explain_demo.py [--rows 300000]
"""
from __future__ import annotations

import argparse
import datetime as dt
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "Backend" / "data" / "database"))
from common import mongo_client, pg_connect  # noqa: E402

lines: list[str] = []


def out(s=""):
    print(s)
    lines.append(s)


def explain(cur, sql: str) -> tuple[str, float]:
    cur.execute("EXPLAIN (ANALYZE, BUFFERS, TIMING OFF, SUMMARY ON) " + sql)
    plan = [r[0] for r in cur.fetchall()]
    ms = float(next(l for l in plan if l.startswith("Execution Time")).split()[2])
    return "\n".join(plan), ms


def postgres_demo(rows: int):
    out("## PostgreSQL — index puis partitionnement (table jetable, rôle inventory_owner)\n")
    with pg_connect("inventory_owner", autocommit=True) as conn, conn.cursor() as cur:
        for t in ("explain_demo_flat", "explain_demo_part"):
            cur.execute(f"DROP TABLE IF EXISTS {t} CASCADE")
        try:
            cols = "id bigint NOT NULL, product_id int NOT NULL, warehouse_id int NOT NULL, quantity_delta int NOT NULL, occurred_at timestamptz NOT NULL"
            cur.execute(f"CREATE TABLE explain_demo_flat ({cols})")
            cur.execute(f"CREATE TABLE explain_demo_part ({cols}, PRIMARY KEY (id, occurred_at)) PARTITION BY RANGE (occurred_at)")
            for m in range(1, 13):
                a, b = f"2026-{m:02d}-01", (f"2026-{m + 1:02d}-01" if m < 12 else "2027-01-01")
                cur.execute(f"CREATE TABLE explain_demo_part_m{m:02d} PARTITION OF explain_demo_part FOR VALUES FROM ('{a}+00') TO ('{b}+00')")
            gen = (f"SELECT g, (1000 + (g * 7919) % 400)::int, (1 + g % 3)::int, ((g % 9) - 4)::int, "
                   f"timestamptz '2026-01-01+00' + (g::double precision / {rows}) * interval '364 days' FROM generate_series(1::bigint, {rows}) g")
            cur.execute(f"INSERT INTO explain_demo_flat {gen}")
            cur.execute(f"INSERT INTO explain_demo_part {gen}")
            cur.execute("ANALYZE explain_demo_flat"); cur.execute("ANALYZE explain_demo_part")
            out(f"Jeu : {rows} lignes réparties sur 12 mois, 400 produits.\n")

            q1 = "SELECT count(*), sum(quantity_delta) FROM explain_demo_flat WHERE product_id = 1234 AND warehouse_id = 2"
            before, t_before = explain(cur, q1)
            cur.execute("CREATE INDEX explain_demo_flat_idx ON explain_demo_flat (product_id, warehouse_id)")
            cur.execute("ANALYZE explain_demo_flat")
            after, t_after = explain(cur, q1)
            out("### 1. Index (product_id, warehouse_id) — requête « historique d'une référence dans un entrepôt »")
            out(f"Avant index : {t_before:.2f} ms\n```\n{before}\n```")
            out(f"Après index : {t_after:.2f} ms\n```\n{after}\n```\n")

            q2 = "SELECT count(*) FROM {t} WHERE occurred_at >= '2026-10-01+00' AND occurred_at < '2026-11-01+00'"
            flat, t_flat = explain(cur, q2.format(t="explain_demo_flat"))
            part, t_part = explain(cur, q2.format(t="explain_demo_part"))
            out("### 2. Partitionnement mensuel — requête « mouvements d'octobre »")
            out(f"Table non partitionnée : {t_flat:.2f} ms\n```\n{flat}\n```")
            out(f"Table partitionnée par mois : {t_part:.2f} ms (une seule partition lue)\n```\n{part}\n```\n")
            out("Lecture : le partitionnement ne remplace pas l'index ; il évite de lire les mois hors période et permet "
                "d'archiver/supprimer un mois par `DETACH PARTITION`. Il est appliqué à `inventory.stock_movements` "
                "(journal append-only) et PAS à `orders.orders`, dont la clé primaire simple est référencée par `order_items`.\n")
        finally:
            for t in ("explain_demo_flat", "explain_demo_part"):
                cur.execute(f"DROP TABLE IF EXISTS {t} CASCADE")


def mongo_demo(rows: int):
    out("## MongoDB — index (collection jetable, utilisateur catalog_owner)\n")
    client = mongo_client("catalog_owner")
    db = client["reloop_catalog"]
    coll = db["explain_demo_catalog"]
    coll.drop()
    try:
        cats = ["pump", "electronic_board", "motor", "sensor", "accessory"]
        coll.insert_many(({"product_id": i, "category": cats[i % 5], "status": "active" if i % 17 else "inactive",
                           "price_cents": 500 + (i * 37) % 40000, "name": f"Pièce {i}"} for i in range(1, rows // 6 + 1)), ordered=False)
        flt = {"category": "motor", "status": "active"}
        stats = lambda: coll.find(flt).sort("name", 1).explain()["executionStats"]
        b = stats()
        coll.create_index([("category", 1), ("status", 1), ("name", 1)], name="explain_demo_idx")
        a = stats()
        out(f"{coll.estimated_document_count()} documents. Filtre {flt} trié par nom.\n")
        out("| | stratégie | docs examinés | docs retournés | temps (ms) |\n|---|---|---|---|---|")
        out(f"| sans index | COLLSCAN + tri mémoire | {b['totalDocsExamined']} | {b['nReturned']} | {b['executionTimeMillis']} |")
        out(f"| index (category, status, name) | IXSCAN, pas de tri | {a['totalDocsExamined']} | {a['nReturned']} | {a['executionTimeMillis']} |\n")
    finally:
        coll.drop()
        client.close()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rows", type=int, default=300_000)
    args = ap.parse_args()
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out(f"# EXPLAIN avant/après — {stamp}\n")
    postgres_demo(args.rows)
    mongo_demo(args.rows)
    path = ROOT / "docs" / "evidence" / f"explain-demo-{stamp}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"\ncompte rendu : {path.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

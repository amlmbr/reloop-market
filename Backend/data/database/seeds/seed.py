#!/usr/bin/env python3
"""Charge le jeu de données synthétique dans PostgreSQL (orders, inventory, payments) et MongoDB (catalogue).

Relançable : chaque ligne a un identifiant déterministe et l'insertion est `ON CONFLICT DO NOTHING` / upsert
`$setOnInsert`. Une seconde exécution ne change rien. Chaque service est chargé avec SON rôle propriétaire :
le seed ne contourne aucune contrainte (clés, CHECK, transitions de statut, capacité).

    .venv/Scripts/python Backend/data/database/seeds/seed.py
"""
from __future__ import annotations

import json
import sys
import unicodedata
from pathlib import Path

from bson import Int64

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import mongo_client, pg_connect  # noqa: E402
import photos  # noqa: E402
from dataset import ANCHOR, PREVIOUS_GENERATED, RESERVATION_TTL, World, build_world, uid  # noqa: E402


def seed_mongo(w: World) -> dict:
    client = mongo_client("catalog_owner")
    db = client["reloop_catalog"]
    inserted = 0
    for p in w.products:
        doc = {k: v for k, v in p.items()}
        doc.setdefault("nature", "motor" if doc["category"] == "motor" else "part")
        res = db.catalog.update_one({"product_id": doc["product_id"]}, {"$setOnInsert": doc}, upsert=True)
        inserted += 1 if res.upserted_id else 0
        # Caractéristiques cohérentes (2026-12-17) : un champ n'est remplacé que s'il porte ENCORE la valeur générée auparavant. Une saisie au back-office est donc conservée, champ par champ,
        # et une fiche dont seule la photo a été changée reçoit quand même les données corrigées.
        current = db.catalog.find_one({"product_id": doc["product_id"], "is_synthetic": True}, {"version": 1, "attributes": 1, "description": 1, "tags": 1})
        former = PREVIOUS_GENERATED.get(doc["sku"], {})
        stale = {f: doc[f] for f in former if current and current.get(f) == former[f] and current.get(f) != doc[f]}
        if stale:
            db.catalog.update_one({"product_id": doc["product_id"], "version": current["version"]}, {"$set": stale})
        # Rattrapage des références créées avant l'ajout des descripteurs commerciaux (2026-11-20) : seuls les champs ABSENTS sont posés, rien n'est écrasé.
        for field in ("sector", "nature", "equipment_family", "brand", "manufacturer_ref"):
            if field in doc:
                db.catalog.update_one({"product_id": doc["product_id"], field: {"$exists": False}}, {"$set": {field: doc[field]}})
        # Photos (2026-11-23) : les illustrations dessinées d'origine sont remplacées par une photo illustrative de FAMILLE, ou par aucune image (« Photo indisponible »).
        # Une référence qui porte déjà une VRAIE image qui n'est pas une photo de famille gérée par ce script (photo de l'exemplaire ou du modèle déposée par un utilisateur) n'est jamais touchée ; les photos de famille sont rafraîchies depuis le manifest.
        # `images_curated` : les images ont été choisies au back-office (ajout, choix dans la bibliothèque ou retrait) : le réensemencement ne les touche plus jamais.
        db.catalog.update_one({"product_id": doc["product_id"], "images_curated": {"$ne": True},
                               "images": {"$not": {"$elemMatch": {"is_placeholder": False, "representation": {"$ne": "family"}}}}}, {"$set": {"images": doc["images"]}})
    for image in photos.library_documents():
        # bibliothèque : créée si absente, métadonnées du manifeste rafraîchies ; la date d'entrée est conservée
        key = image.pop("_id")
        db.media.update_one({"_id": key}, {"$set": image, "$setOnInsert": {"created_at": ANCHOR, "updated_at": ANCHOR}}, upsert=True)
    top = max(p["product_id"] for p in w.products)
    # Compteur monotone : jamais en dessous du plus grand product_id existant, donc aucune réutilisation.
    db.counters.update_one({"_id": "product_id"}, {"$max": {"seq": Int64(top)}}, upsert=True)
    return {"products_inserted": inserted, "counter": db.counters.find_one({"_id": "product_id"})["seq"]}


def _outbox(cur, events: list[dict]) -> int:
    n = 0
    for e in events:
        cur.execute(
            """INSERT INTO outbox_events (event_id, event_type, schema_version, aggregate_type, aggregate_id,
                                          correlation_id, occurred_at, payload, created_at)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (event_id) DO NOTHING""",
            (e["event_id"], e["event_type"], e["schema_version"], e["aggregate_type"], e["aggregate_id"],
             e["correlation_id"], e["occurred_at"], json.dumps(e["payload"]), e["occurred_at"]))
        n += cur.rowcount
    return n


def _sync_sequences(cur, pairs: list[tuple[str, str]]):
    for table, col in pairs:
        cur.execute(f"SELECT setval(pg_get_serial_sequence('{table}', '{col}'), GREATEST(COALESCE(MAX({col}), 1), 1)) FROM {table}")


def seed_orders(w: World) -> dict:
    stats = {"customers": 0, "orders": 0, "events": 0}
    with pg_connect("orders_owner") as conn, conn.cursor() as cur:
        for c in w.customers:
            cur.execute(
                """INSERT INTO customers (id, company_name, contact_name, email, phone, address_line1, postal_code, city,
                                          country_code, is_synthetic, created_at, updated_at)
                   VALUES (%(id)s,%(company_name)s,%(contact_name)s,%(email)s,%(phone)s,%(address_line1)s,%(postal_code)s,
                           %(city)s,%(country_code)s,%(is_synthetic)s,%(created_at)s,%(created_at)s)
                   ON CONFLICT (id) DO NOTHING""", c)
            stats["customers"] += cur.rowcount
        # Association (extension documentée) : client commercial <-> compte Keycloak de démonstration, par `iss` + `sub`.
        # Les `sub` sont fixés dans le realm importé (Backend/infrastructure/keycloak/realm). Jamais l'email, aucune FK.
        import os
        issuer = os.environ.get("KEYCLOAK_PUBLIC_URL", "http://localhost:18080").rstrip("/") + "/realms/reloop"
        for cid, sub in ((1, "00000000-0000-4000-8000-0000000000c1"), (2, "00000000-0000-4000-8000-0000000000c2")):
            cur.execute("UPDATE customers SET auth_issuer = %s, auth_subject = %s WHERE id = %s AND auth_subject IS NULL", (issuer, sub, cid))
        # Livreurs de démonstration (ADR-031) : profils SYNTHÉTIQUES ; les deux premiers sont rapprochés des comptes courier.a / courier.b du realm (sub fixes), les autres
        # n'ont pas d'identité. Zones = départements des villes du jeu de démonstration ; ON CONFLICT : le rejeu ne duplique rien et ne remet pas à zéro la disponibilité.
        zones = ["06", "13", "31", "33", "35", "44", "59", "67", "69", "75"]
        couriers = [(1, "00000000-0000-4000-8000-0000000000d1", "Camille Coursier", zones, 5), (2, "00000000-0000-4000-8000-0000000000d2", "Basile Coursier", ["69", "13", "06"], 3),
                    (3, None, "Dina Dupont (sans compte)", ["75", "59"], 4), (4, None, "Émile Express (sans compte)", ["33", "31", "44", "35"], 4)]
        for cid, sub, name, zs, cap in couriers:
            cur.execute("""INSERT INTO couriers (id, identity_issuer, identity_subject, display_name, zones, capacity, active, available, is_synthetic)
                           VALUES (%s,%s,%s,%s,%s,%s,TRUE,FALSE,TRUE) ON CONFLICT (id) DO NOTHING""", (cid, issuer if sub else None, sub, name, zs, cap))
        for o in w.orders:
            cur.execute(
                """INSERT INTO orders (id, customer_id, status, total_cents, currency, is_synthetic, created_at, updated_at)
                   VALUES (%s,%s,'PENDING',%s,'EUR',TRUE,%s,%s) ON CONFLICT (id) DO NOTHING""",
                (o.id, o.customer_id, o.total_cents, o.created_at, o.created_at))
            if cur.rowcount == 0:
                continue  # déjà chargée : on ne rejoue ni lignes ni transitions
            stats["orders"] += 1
            for l in o.lines:
                p = l["product"]
                cur.execute(
                    """INSERT INTO order_items (order_id, product_id, product_sku, product_name, quantity, unit_price_cents)
                       VALUES (%s,%s,%s,%s,%s,%s)""",
                    (o.id, p["product_id"], p["sku"], p["name"], l["quantity"], l["unit_price_cents"]))
            for frm, to, t in o.transitions:
                if frm is not None:  # le trigger valide la transition ; updated_at explicite = rejeu d'historique
                    cur.execute("UPDATE orders SET status = %s, updated_at = %s WHERE id = %s", (to, t, o.id))
                cur.execute(
                    """INSERT INTO order_status_history (order_id, from_status, to_status, changed_at, actor, correlation_id)
                       VALUES (%s,%s,%s,%s,'seed',%s)""", (o.id, frm, to, t, f"seed-order-{o.id}"))
            cur.execute(
                """INSERT INTO saga_instances (id, order_id, state, steps_completed, reservation_id, payment_id,
                                               created_at, updated_at)
                   VALUES (gen_random_uuid(), %s,%s,%s,%s,%s,%s,%s)""",
                (o.id, o.saga_state if o.saga_state != "STARTED" else "COMPLETED", json.dumps(o.saga_steps),
                 o.reservations[-1].id if o.reservations else None,
                 uid("payment", o.id) if o.attempts else None, o.created_at, o.updated_at))
        stats["events"] = _outbox(cur, w.events["orders"])
        _sync_sequences(cur, [("customers", "id"), ("orders", "id"), ("order_items", "id"), ("order_status_history", "id"), ("couriers", "id")])
        conn.commit()
    return stats


def seed_inventory(w: World) -> dict:
    stats = {"warehouses": 0, "stock_rows": 0, "reservations": 0, "movements": 0, "events": 0}
    with pg_connect("inventory_owner") as conn, conn.cursor() as cur:
        for wh in w.warehouses:
            cur.execute(
                """INSERT INTO warehouses (id, code, name, location, capacity_units, created_at, updated_at)
                   VALUES (%(id)s,%(code)s,%(name)s,%(location)s,%(capacity_units)s,%(created_at)s,%(created_at)s)
                   ON CONFLICT (id) DO NOTHING""", wh)
            stats["warehouses"] += cur.rowcount
            # Capacité RECALCULÉE (café + catalogue additif éventuel) : ne l'élève JAMAIS en dessous de l'existant, ne la réduit jamais
            # (un entrepôt déjà seedé avant l'ajout d'un secteur a une capacité d'origine trop juste pour le nouveau stock ; ce correctif est
            # sans effet si l'environnement vient d'être créé, la valeur insérée ci-dessus étant déjà la bonne).
            cur.execute("UPDATE warehouses SET capacity_units = %(capacity_units)s, updated_at = %(created_at)s WHERE id = %(id)s AND capacity_units < %(capacity_units)s", wh)
        fresh = set()
        for (pid, wid), s in sorted(w.stock.items()):
            cur.execute(
                """INSERT INTO stock (product_id, warehouse_id, quantity_on_hand, quantity_reserved, reorder_threshold, updated_at)
                   VALUES (%s,%s,%s,%s,%s,%s) ON CONFLICT (product_id, warehouse_id) DO NOTHING""",
                (pid, wid, s["on_hand"], s["reserved"], s["threshold"], ANCHOR))
            if cur.rowcount:
                fresh.add((pid, wid))
        stats["stock_rows"] = len(fresh)
        for o in w.orders:
            for r in o.reservations:
                cur.execute(
                    """INSERT INTO reservations (id, order_id, idempotency_ref, status, expires_at, release_reason, confirmed_at,
                                                 released_at, consumed_at, created_at, updated_at)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (id) DO NOTHING""",
                    (r.id, o.id, r.ref, r.status, r.created_at + RESERVATION_TTL, r.release_reason, r.confirmed_at,
                     r.released_at, r.consumed_at, r.created_at, r.consumed_at or r.released_at or r.confirmed_at or r.created_at))
                if cur.rowcount:
                    stats["reservations"] += 1
                    for pid, wid, q in r.items:
                        cur.execute("INSERT INTO reservation_items (reservation_id, product_id, warehouse_id, quantity) VALUES (%s,%s,%s,%s)",
                                    (r.id, pid, wid, q))
        main_movements = [m for m in w.movements if m.get("batch", "main") == "main"]
        extra_movements = [m for m in w.movements if m.get("batch") == "extra"]
        if fresh:  # mouvements du jeu café : seulement à la première charge (le journal est append-only, jamais rejoué)
            cur.execute("SELECT count(*) FROM stock_movements")
            if cur.fetchone()[0] == 0:
                for m in main_movements:
                    cur.execute(
                        """INSERT INTO stock_movements (product_id, warehouse_id, movement_type, quantity_delta, reserved_delta,
                                                        reservation_id, reference, correlation_id, occurred_at)
                           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                        (m["product_id"], m["warehouse_id"], m["movement_type"], m["quantity_delta"], m["reserved_delta"],
                         m["reservation_id"], m["reference"], m["correlation_id"], m["occurred_at"]))
                    stats["movements"] += 1
        if extra_movements:  # catalogue additif (autres secteurs) : ajouté APRÈS la première charge -> idempotent par product_id, pas par « table vide »
            cur.execute("SELECT DISTINCT product_id FROM stock_movements WHERE product_id = ANY(%s)", (sorted({m["product_id"] for m in extra_movements}),))
            already = {r[0] for r in cur.fetchall()}
            for m in extra_movements:
                if m["product_id"] in already:
                    continue
                cur.execute(
                    """INSERT INTO stock_movements (product_id, warehouse_id, movement_type, quantity_delta, reserved_delta,
                                                    reservation_id, reference, correlation_id, occurred_at)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                    (m["product_id"], m["warehouse_id"], m["movement_type"], m["quantity_delta"], m["reserved_delta"],
                     m["reservation_id"], m["reference"], m["correlation_id"], m["occurred_at"]))
                stats["movements"] += 1
        stats["events"] = _outbox(cur, w.events["inventory"])
        _sync_sequences(cur, [("warehouses", "id"), ("reservation_items", "id")])
        conn.commit()
    return stats


def seed_payments(w: World) -> dict:
    stats = {"payments": 0, "attempts": 0, "events": 0}
    with pg_connect("payments_owner") as conn, conn.cursor() as cur:
        for o in w.orders:
            if not o.attempts:
                continue
            last = o.attempts[-1]
            pid = uid("payment", o.id)
            ref = f"SIM-{o.id:06d}" if last["status"] == "SUCCEEDED" else None
            cur.execute(
                """INSERT INTO payments (id, order_id, amount_cents, currency, status, provider_reference, created_at, updated_at)
                   VALUES (%s,%s,%s,'EUR',%s,%s,%s,%s) ON CONFLICT (id) DO NOTHING""",
                (pid, o.id, o.total_cents, last["status"], ref, o.attempts[0]["requested_at"], last["completed_at"]))
            if cur.rowcount == 0:
                continue
            stats["payments"] += 1
            for a in o.attempts:
                cur.execute(
                    """INSERT INTO payment_attempts (id, payment_id, attempt_no, idem_key, is_business_retry, status,
                                                     provider_reference, decline_reason, requested_at, completed_at)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                    (uid("attempt", o.id, a["no"]), pid, a["no"], f"seed-order-{o.id}-pay-{a['no']}", a["retry"], a["status"],
                     f"SIM-{o.id:06d}" if a["status"] == "SUCCEEDED" else None, a["reason"], a["requested_at"], a["completed_at"]))
                stats["attempts"] += 1
        stats["events"] = _outbox(cur, w.events["payments"])
        conn.commit()
    return stats


def wait_ready(timeout_s: int = 90) -> None:
    """`docker compose up -d` rend la main avant la fin de mongo-init / des migrations : on attend l'état attendu."""
    import time
    deadline, last = time.time() + timeout_s, None
    while time.time() < deadline:
        try:
            with pg_connect("orders_owner") as c, c.cursor() as cur:
                cur.execute("SELECT to_regclass('orders.orders')")
                pg_ok = cur.fetchone()[0] is not None
            cl = mongo_client("catalog_owner")
            try:
                mongo_ok = "counters" in cl["reloop_catalog"].list_collection_names()
            finally:
                cl.close()
            if pg_ok and mongo_ok:
                return
        except Exception as exc:  # base ou utilisateur pas encore prêt
            last = exc
        time.sleep(2)
    raise SystemExit(f"bases non prêtes après {timeout_s}s (dernière erreur : {last}). Vérifiez `docker compose --profile core ps -a`.")


def seed_alert_subscriptions(w: World) -> dict:
    """Abonnements de DÉMONSTRATION aux e-mails d'alerte (ADR-033) : adresses fictives en `reloop.example`, marquées synthétiques ; elles ne reçoivent que dans le serveur de CAPTURE (jamais par un
    transport réel). Ignorés si la migration des incidents n'est pas encore appliquée."""
    rows = [("logistics", "logistique@reloop.example", ["LOW_STOCK", "WAREHOUSE_SATURATION"], "WARNING", 30), ("admin", "exploitation@reloop.example", None, "CRITICAL", 60)]
    n = 0
    with pg_connect("analytics_owner") as conn, conn.cursor() as cur:
        cur.execute("SELECT to_regclass('alert_subscriptions') IS NOT NULL")
        if not cur.fetchone()[0]:
            return {"subscriptions": 0, "skipped": "migration absente"}
        for team, email, types, sev, remind in rows:
            cur.execute("""INSERT INTO alert_subscriptions (team, email, alert_types, min_severity, remind_after_min, is_synthetic, created_by)
                           VALUES (%s, %s, %s, %s, %s, TRUE, 'seed') ON CONFLICT (team, email) DO NOTHING""", (team, email, types, sev, remind))
            n += cur.rowcount
        conn.commit()
    return {"subscriptions": n}


def seed_repairers(w: World) -> dict:
    """Annuaire de DÉMONSTRATION des réparateurs partenaires (ADR-044) : entreprises FICTIVES (adresses en `reloop.example`, reçues par le serveur de capture), marquées synthétiques,
    sans certification ni agrément inventé. Rejouable : un réparateur déjà présent (même nom) n'est ni modifié ni dupliqué. Ignoré si la migration n'est pas encore appliquée."""
    all_cat = ["PUMP", "ELECTRONIC_BOARD", "MOTOR", "SENSOR", "ACCESSORY"]
    rows = [  # nom, ville, secteurs, catégories, disponibilité, charge max, spécialités
        ("Atelier Démo Aéro Toulouse", "Toulouse", ["AERONAUTICS"], ["MOTOR", "PUMP", "SENSOR"], "AVAILABLE", 4, "Moteurs auxiliaires, pompes hydrauliques et capteurs d'avionique civile"),
        ("Aéro Maintenance Démo Bordeaux", "Bordeaux", ["AERONAUTICS", "INDUSTRIAL"], ["ELECTRONIC_BOARD", "SENSOR"], "LIMITED", 3, "Cartes électroniques et capteurs, séries courtes"),
        ("Garage Démo Moteurs Lyon", "Lyon", ["AUTOMOTIVE"], ["MOTOR", "PUMP"], "AVAILABLE", 6, "Moteurs et pompes de véhicules légers et utilitaires"),
        ("Auto Électronique Démo Nantes", "Nantes", ["AUTOMOTIVE"], ["ELECTRONIC_BOARD", "SENSOR"], "AVAILABLE", 5, "Calculateurs et capteurs automobiles"),
        ("Rail Atelier Démo Lille", "Lille", ["RAIL"], ["MOTOR", "PUMP", "ELECTRONIC_BOARD"], "AVAILABLE", 4, "Moteurs de traction, pompes et électronique de matériel roulant"),
        ("Ferro Services Démo Metz", "Metz", ["RAIL", "INDUSTRIAL"], all_cat, "LIMITED", 3, "Maintenance de matériel ferroviaire et industriel"),
        ("Industrie Réparation Démo Strasbourg", "Strasbourg", ["INDUSTRIAL"], all_cat, "AVAILABLE", 8, "Réparation d'équipements industriels toutes catégories"),
        ("Maintenance Pompes Démo Marseille", "Marseille", ["INDUSTRIAL", "MARITIME"], ["PUMP"], "AVAILABLE", 5, "Pompes industrielles et de circuits marins"),
        ("Naval Moteurs Démo Brest", "Brest", ["MARITIME"], ["MOTOR"], "UNAVAILABLE", 3, "Moteurs de navires (indisponible : démonstration d'un réparateur écarté)"),
        ("Agri Réparation Démo Rennes", "Rennes", ["AGRICULTURE"], ["MOTOR", "PUMP"], "AVAILABLE", 5, "Moteurs et pompes de machines agricoles"),
        ("Chantier Équipements Démo Dijon", "Dijon", ["CONSTRUCTION"], ["MOTOR", "PUMP", "SENSOR"], "AVAILABLE", 5, "Engins et équipements de chantier"),
        ("Électroménager Pro Démo Nice", "Nice", ["HOME_APPLIANCES"], ["ELECTRONIC_BOARD", "MOTOR"], "AVAILABLE", 6, "Cartes et moteurs d'appareils professionnels"),
    ]
    n = 0
    with pg_connect("repairs_owner") as conn, conn.cursor() as cur:
        cur.execute("SELECT to_regclass('repairers') IS NOT NULL")
        if not cur.fetchone()[0]:
            return {"repairers": 0, "skipped": "migration absente"}
        for name, city, sectors, cats, availability, capacity, specialties in rows:
            ascii_name = unicodedata.normalize("NFKD", name.lower()).encode("ascii", "ignore").decode()
            slug = "".join(ch for ch in ascii_name.replace(" ", "-") if ch.isalnum() or ch == "-")
            cur.execute("""INSERT INTO repairers (id, name, contact_name, email, phone, city, country, sectors, categories, specialties, availability, max_open_jobs, active, synthetic)
                           VALUES (gen_random_uuid(), %s, 'Contact démonstration', %s, '+33 0 00 00 00 00', %s, 'FR', %s, %s, %s, %s, %s, TRUE, TRUE)
                           ON CONFLICT (lower(name)) DO NOTHING""",
                        (name, f"contact@{slug}.reloop.example", city, sectors, cats, specialties, availability, capacity))
            n += cur.rowcount
        conn.commit()
    return {"repairers": n}


def main() -> int:
    wait_ready()
    w = build_world()
    print("jeu de données SYNTHÉTIQUE (graine déterministe) :",
          f"{len(w.products)} produits, {len(w.customers)} clients, {len(w.orders)} commandes, {len(w.movements)} mouvements")
    for name, fn in (("mongo", seed_mongo), ("orders", seed_orders), ("inventory", seed_inventory), ("payments", seed_payments), ("alerts", seed_alert_subscriptions), ("repairers", seed_repairers)):
        print(f"[{name}]", fn(w))
    return 0


if __name__ == "__main__":
    sys.exit(main())

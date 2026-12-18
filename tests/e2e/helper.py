#!/usr/bin/env python3
"""Assistant des tests de bout en bout (Playwright) : prépare des données ISOLÉES et nettoie.
Utilise les vrais services et les vrais jetons Keycloak ; les mots de passe sont lus dans .env par les modules existants (jamais affichés).

  helper.py setup                      -> crée 4 produits d'essai (RL-TST-<exécution>-E2E-*) et imprime leurs ids en JSON
  helper.py archive <product_id>       -> archive le produit (catalog_manager)
  helper.py order <customer|customer_b> <product_id> <qty>  -> crée une commande pour ce client, imprime {id,status}
  helper.py orders-count <product_id>  -> nombre de commandes contenant ce produit
  helper.py ship <order_id>            -> la logistique passe la commande en préparation puis expédiée (le livreur prend le colis)
  helper.py prepare <order_id>         -> la logistique passe la commande en préparation (la livraison peut alors être déclarée prête)
  helper.py delivery-steps <order_id> <étapes>  -> joue des étapes de livraison par l'API : ready, assign, pickup, start, incident, retry, confirm (séparées par des virgules)
  helper.py delivery-id <order_id>     -> identifiant de la livraison d'une commande
  helper.py alert-raise [sévérité] [type]  -> le moteur d'une règle constate une condition (même SQL que le pipeline) ; imprime {key, incident}
  helper.py alert-resolve <clé>        -> le moteur constate que la condition a disparu
  helper.py customer                   -> crée un client commercial d'essai (non synthétique, purgé par cleanup)
  helper.py orders-since <heures>      -> nombre de commandes créées sur la période (lecture directe du service)
  helper.py order-created <id>         -> created_at (ISO UTC) d'une commande ; helper.py orders-window <from> <to> -> nombre de commandes dans [from, to[ (API)
  helper.py warehouse <id>             -> code, nom et taux de remplissage d'un entrepôt
  helper.py generate <scénario> [args] -> publie des événements synthétiques dans Kafka (générateur de la plateforme de données)
  helper.py repairs-setup              -> crée un modèle d'équipement, 3 pièces compatibles et leurs exemplaires certifiés (RL-TST-<exécution>-E2E-*)
  helper.py unit-status <unit_id>      -> état de l'exemplaire côté inventaire
  helper.py repair-create <customer|customer_b> <modèle> [urgence] [secteur]  -> crée une demande de réparation (API) et imprime {id, status}
  helper.py repair-overdue <id>        -> fait passer l'échéance de la demande dans le passé (simule le temps qui passe)
  helper.py unit-reserve <unit_id>     -> un autre acteur réserve l'exemplaire (compte de service)
  helper.py repair-status <id>         -> statut de la demande (lu par le personnel)
  helper.py offers-setup               -> 3 produits d'essai et 2 remises entre eux (les offres de démonstration ne sont pas touchées)
  helper.py offers-pair                -> une remise publiée que la fiche du produit principal affiche réellement
  helper.py cleanup                    -> purge tout ce que les tests ont créé
"""
import json
import subprocess
import sys
import time
import uuid
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[2]
for p in (ROOT / "tests", ROOT / "tests" / "integration" / "auth", ROOT / "tests" / "integration" / "services", ROOT / "Backend" / "data" / "database"):
    sys.path.insert(0, str(p))
import kc  # noqa: E402
import run_guard  # noqa: E402  (verrou d'exécution et propriété des données : tests/run_guard.py)
from conftest import CATALOG, INVENTORY, ORDERS, auth, purge_test_data, q  # noqa: E402
from common import pg_superuser  # noqa: E402

PUMP = {"voltage": 230, "flow_rate": 150, "pressure": 15, "dimensions": {"length_mm": 100}}


def gql(token, query, variables):
    r = httpx.post(CATALOG, json={"query": query, "variables": variables}, headers=auth(token), timeout=30)
    d = r.json()
    if d.get("errors"):
        raise SystemExit(f"GraphQL : {d['errors'][0]}")
    return d["data"]


def make_product(cm, sa, name, price, stock):
    sku = run_guard.new_sku("E2E")
    pid = gql(cm, "mutation($i: CreateProductInput!){ createProduct(input:$i){ productId version } }",
              {"i": {"sku": sku, "name": name, "category": "PUMP", "priceCents": price, "attributes": PUMP, "publish": True}})["createProduct"]["productId"]
    r = httpx.post(f"{INVENTORY}/v1/inventory", json={"product_id": pid, "warehouse_id": 3, "quantity": stock},
                   headers={**auth(sa), "Idempotency-Key": "e2e-" + uuid.uuid4().hex}, timeout=30)
    r.raise_for_status()
    return pid


def main():
    cmd = sys.argv[1]
    if cmd in ("setup", "repairs-setup", "offers-setup", "cleanup"):
        run_guard.current_run()          # sans exécution active (verrou), ni création ni purge : lancer par `npm run e2e` ou `python scripts/run_tests.py --level e2e`
    pw = kc.seed_password()
    if cmd == "setup":
        purge_test_data()
        cm = kc.login("reloop-admin-web", "catalog.demo", pw).access_token
        sa = kc.service_token()["access_token"]
        data = {
            "ok": make_product(cm, sa, "E2E Pompe d'essai OK", 5000, 30),
            "low": make_product(cm, sa, "E2E Pompe d'essai stock faible", 4000, 3),
            "decline": make_product(cm, sa, "E2E Pompe d'essai refus", 2_100_000, 3),
            "archive": make_product(cm, sa, "E2E Pompe d'essai archivée", 3000, 10),
        }
        print(json.dumps(data))
    elif cmd == "archive":
        cm = kc.login("reloop-admin-web", "catalog.demo", pw).access_token
        pid = int(sys.argv[2])
        ver = gql(cm, "query($i:Int!){ product(productId:$i){ version } }", {"i": pid})["product"]["version"]
        gql(cm, "mutation($i:Int!,$v:Int!){ archiveProduct(productId:$i, expectedVersion:$v){ status } }", {"i": pid, "v": ver})
        print(json.dumps({"archived": pid}))
    elif cmd == "order":
        who, pid, qty = sys.argv[2], int(sys.argv[3]), int(sys.argv[4])
        client, user = ("reloop-customer-web", "customer.a") if who == "customer" else ("reloop-customer-web", "customer.b")
        tok = kc.login(client, user, pw).access_token
        r = httpx.post(f"{ORDERS}/v1/orders", json={"items": [{"product_id": pid, "quantity": qty}]},
                       headers={**auth(tok), "Idempotency-Key": "e2e-" + uuid.uuid4().hex}, timeout=60)
        r.raise_for_status()
        print(json.dumps({"id": r.json()["id"], "status": r.json()["status"]}))
    elif cmd == "ship":
        lg = kc.login("reloop-admin-web", "logistics.demo", pw).access_token
        for target in ("PREPARING", "SHIPPED"):
            r = httpx.post(f"{ORDERS}/v1/orders/{int(sys.argv[2])}/transitions", json={"to": target}, headers=auth(lg), timeout=60)
            r.raise_for_status()
        print(json.dumps({"id": int(sys.argv[2]), "status": r.json()["status"]}))
    elif cmd == "prepare":
        lg = kc.login("reloop-admin-web", "logistics.demo", pw).access_token
        r = httpx.post(f"{ORDERS}/v1/orders/{int(sys.argv[2])}/transitions", json={"to": "PREPARING"}, headers=auth(lg), timeout=60)
        r.raise_for_status()
        print(json.dumps({"id": int(sys.argv[2]), "status": r.json()["status"]}))
    elif cmd == "delivery-id":
        lg = kc.login("reloop-admin-web", "logistics.demo", pw).access_token
        items = httpx.get(f"{ORDERS}/v1/deliveries", params={"q": sys.argv[2]}, headers=auth(lg), timeout=30).json()["items"]
        print(json.dumps({"id": next(d["id"] for d in items if d["order_id"] == int(sys.argv[2]))}))
    elif cmd == "delivery-steps":
        oid = int(sys.argv[2])
        lg = kc.login("reloop-admin-web", "logistics.demo", pw).access_token
        co = kc.login("reloop-admin-web", "courier.a", pw).access_token
        items = httpx.get(f"{ORDERS}/v1/deliveries", params={"q": str(oid)}, headers=auth(lg), timeout=30).json()["items"]
        did = next(d["id"] for d in items if d["order_id"] == oid)
        last = None
        for step in sys.argv[3].split(","):
            tok, action, body = {"ready": (lg, "ready", {}), "assign": (lg, "assign", {"courier_id": 1, "reason": "essai de bout en bout"}), "pickup": (co, "pickup", {}),
                                 "start": (co, "start", {}), "retry": (co, "start", {}), "incident": (co, "incident", {"kind": "CUSTOMER_ABSENT", "note": "personne sur place"}),
                                 "confirm": (co, "confirm", {"received_by": "Accueil"})}[step]
            r = httpx.post(f"{ORDERS}/v1/deliveries/{did}/{action}", json=body, headers=auth(tok), timeout=60)
            r.raise_for_status()
            last = r.json()["delivery"]["status"]
        print(json.dumps({"delivery": did, "status": last}))
    elif cmd == "alert-raise":
        from common import pg_connect
        severity = sys.argv[2] if len(sys.argv) > 2 else "WARNING"
        kind = sys.argv[3] if len(sys.argv) > 3 else "LOW_STOCK"
        n = 99_000_000 + uuid.uuid4().int % 900_000
        key, subject = (f"LOW_STOCK:{n}:3", f"{n}/3") if kind == "LOW_STOCK" else (f"{kind}:TST-{uuid.uuid4().hex[:8]}", None)
        insert = "INSERT INTO alerts (alert_key, alert_type, severity, subject, message, raised_at, last_seen_at, active) VALUES (%s, %s, %s, %s, %s, now(), now(), TRUE)"
        if kind == "CART_ABANDONED":
            # Aucun panier réel ne soutient l'alerte de test : le moteur (Spark, toutes les 30 s) la ferme à bon droit à son passage suivant. On attend donc qu'il vienne de passer
            # (une alerte témoin est fermée) avant de lever l'alerte utilisée par le scénario. Sans moteur actif, la témoin reste ouverte et on continue après le délai.
            probe = f"{kind}:TST-{uuid.uuid4().hex[:8]}"
            with pg_connect("analytics_writer") as c:
                c.execute(insert, (probe, kind, severity, None, f"Alerte témoin de synchronisation ({probe})"))
            deadline = time.monotonic() + 75
            while time.monotonic() < deadline:
                with pg_connect("analytics_writer") as c:
                    if not c.execute("SELECT active FROM alerts WHERE alert_key = %s AND active", (probe,)).fetchone():
                        break
                time.sleep(1)
        with pg_connect("analytics_writer") as c:
            c.execute(insert, (key, kind, severity, subject, f"Alerte de test de bout en bout ({key})"))
        with pg_superuser() as c:
            c.autocommit = True
            iid = c.execute("SELECT id FROM analytics.alert_incidents WHERE alert_key = %s", (key,)).fetchone()[0]
        print(json.dumps({"key": key, "incident": iid}))
    elif cmd == "alert-resolve":
        from common import pg_connect
        with pg_connect("analytics_writer") as c:
            c.execute("UPDATE alerts SET active = FALSE WHERE alert_key = %s AND active", (sys.argv[2],))
        print(json.dumps({"key": sys.argv[2], "resolved": True}))
    elif cmd == "user-delete":               # compte créé par le scénario d'inscription (préfixe tst-e2e- seulement), avec ses préférences
        assert sys.argv[2].startswith("tst-e2e-"), "seuls les comptes d'essai sont supprimables"
        from common import pg_connect
        admin = kc.Admin()
        found = [u for u in admin.get(f"/users?username={sys.argv[2]}&exact=true")]
        for u in found:
            httpx.delete(f"{kc.BASE}/admin/realms/reloop/users/{u['id']}", headers=admin.h, timeout=20).raise_for_status()
            with pg_connect("orders_owner") as c:
                c.execute("DELETE FROM user_preferences WHERE auth_subject = %s", (u["id"],))
                c.commit()
        print(json.dumps({"deleted": len(found)}))
    elif cmd == "library-delete":            # image(s) importée(s) par un scénario, repérées par le fabricant fictif ou le texte de description de test : retirées par l'API (refusé si encore affichées)
        token = kc.login("reloop-admin-web", "admin.demo", kc.seed_password()).access_token
        base = "http://127.0.0.1:18081/v1/catalog/library"
        items = httpx.get(base, headers={"Authorization": f"Bearer {token}"}, params={"q" if len(sys.argv) > 3 else "manufacturer": sys.argv[2], "page_size": 48}, timeout=30).json().get("items", [])
        print(json.dumps({"deleted": [httpx.delete(f"{base}/{i['id']}", headers={"Authorization": f"Bearer {token}"}, timeout=30).status_code for i in items]}))
    elif cmd == "weekly-report-latest":      # le rapport COURANT le plus récent, tel que stocké : référence de comparaison de l'écran
        with pg_superuser() as c:
            c.autocommit = True
            r = c.execute("SELECT id, week_label, revision, gross_paid_cents, net_cash_cents, refunds_cents FROM analytics.weekly_revenue_reports WHERE status = 'CURRENT' "
                          "ORDER BY week_start DESC, revision DESC LIMIT 1").fetchone()
        print(json.dumps({"id": r[0], "week_label": r[1], "revision": r[2], "gross": r[3], "net": r[4], "refunds": r[5]}))
    elif cmd == "orders-count":
        with pg_superuser() as c:
            c.autocommit = True
            print(json.dumps({"count": q(c, "SELECT count(DISTINCT order_id) FROM orders.order_items WHERE product_id = %s", (int(sys.argv[2]),))[0][0]}))
    elif cmd == "customer":
        tok = kc.login("reloop-admin-web", "sales.demo", pw).access_token
        r = httpx.post(f"{ORDERS}/v1/customers", json={"company_name": "E2E Société Back-office", "email": f"e2e-{uuid.uuid4().hex[:6]}@example.test"},
                       headers=auth(tok), timeout=30)
        r.raise_for_status()
        print(json.dumps({"id": r.json()["id"], "company_name": r.json()["company_name"]}))
    elif cmd == "order-created":      # instant de création (ISO UTC, précision de l'API) d'une commande
        tok = kc.login("reloop-admin-web", "admin.demo", pw).access_token
        r = httpx.get(f"{ORDERS}/v1/orders/{int(sys.argv[2])}", headers=auth(tok), timeout=30)
        r.raise_for_status()
        print(json.dumps({"created_at": r.json()["created_at"]}))
    elif cmd == "orders-window":      # nombre de commandes créées dans [from, to[ (lecture directe de l'API : la vérité côté serveur)
        tok = kc.login("reloop-admin-web", "admin.demo", pw).access_token
        r = httpx.get(f"{ORDERS}/v1/orders", params={"from": sys.argv[2], "to": sys.argv[3], "page_size": 1}, headers=auth(tok), timeout=30)
        r.raise_for_status()
        print(json.dumps({"total": r.json()["total"]}))
    elif cmd == "orders-since":
        from datetime import datetime, timedelta, timezone
        tok = kc.login("reloop-admin-web", "admin.demo", pw).access_token
        since = (datetime.now(timezone.utc) - timedelta(hours=int(sys.argv[2]))).isoformat()
        r = httpx.get(f"{ORDERS}/v1/orders", params={"from": since, "page_size": 1}, headers=auth(tok), timeout=30)
        r.raise_for_status()
        print(json.dumps({"total": r.json()["total"]}))
    elif cmd == "warehouse":
        tok = kc.login("reloop-admin-web", "admin.demo", pw).access_token
        r = httpx.get(f"{INVENTORY}/v1/warehouses", headers=auth(tok), timeout=30)
        r.raise_for_status()
        w = next(x for x in r.json() if x["id"] == int(sys.argv[2]))
        print(json.dumps({"code": w["code"], "fill_rate_pct": w["fill_rate_pct"], "name": w["name"]}))
    elif cmd == "repairs-setup":
        cm = kc.login("reloop-admin-web", "catalog.demo", pw).access_token
        lg = kc.login("reloop-admin-web", "logistics.demo", pw).access_token
        model = "E2E Machine " + uuid.uuid4().hex[:6].upper()
        pump = {"voltage": 230, "flow_rate": 150, "pressure": 15, "dimensions": {"length_mm": 100}}

        def product(name, price, validated):
            sku = run_guard.new_sku("E2E")
            comp = [{"equipmentModel": model, "validated": validated, "source": "constructeur" if validated else None}]
            return gql(cm, "mutation($i: CreateProductInput!){ createProduct(input:$i){ productId } }",
                       {"i": {"sku": sku, "name": name, "category": "PUMP", "priceCents": price, "attributes": pump, "compatibility": comp, "publish": True}})["createProduct"]["productId"]

        def certified(pid, grade):
            u = httpx.post(f"{INVENTORY}/v1/inventory/units", json={"product_id": pid, "warehouse_id": 3, "serial_number": f"E2E-{uuid.uuid4().hex[:8].upper()}"}, headers=auth(lg), timeout=30)
            u.raise_for_status()
            c = httpx.post(f"{INVENTORY}/v1/inventory/units/{u.json()['id']}/quality-checks", json={"check_type": "FUNCTIONAL", "result": "PASS", "grade": grade}, headers=auth(lg), timeout=30)
            c.raise_for_status()
            return c.json()

        valid, doc, nounit = product("E2E Pompe validée", 12000, True), product("E2E Pompe documentée", 8000, False), product("E2E Pompe sans exemplaire", 7000, True)
        ua, ud = certified(valid, "A"), certified(doc, "C")
        httpx.post(f"{INVENTORY}/v1/inventory/units", json={"product_id": nounit, "warehouse_id": 3, "serial_number": f"E2E-{uuid.uuid4().hex[:8].upper()}"}, headers=auth(lg), timeout=30).raise_for_status()
        print(json.dumps({"model": model, "valid": valid, "doc": doc, "nounit": nounit, "unit_a": ua["id"], "serial_a": ua["serial_number"], "unit_doc": ud["id"]}))
    elif cmd == "unit-status":
        tok = kc.login("reloop-admin-web", "admin.demo", pw).access_token
        r = httpx.get(f"{INVENTORY}/v1/inventory/units/{sys.argv[2]}", headers=auth(tok), timeout=30)
        r.raise_for_status()
        print(json.dumps({"status": r.json()["status"], "installed_on": r.json()["installed_on"]}))
    elif cmd == "unit-reserve":  # un AUTRE acteur réserve l'exemplaire (compte de service, réparation fictive)
        sa = kc.service_token()["access_token"]
        r = httpx.post(f"{INVENTORY}/v1/inventory/units/{sys.argv[2]}/reserve", json={"repair_id": str(uuid.uuid4())},
                       headers={**auth(sa), "Idempotency-Key": "e2e-" + uuid.uuid4().hex}, timeout=30)
        r.raise_for_status()
        print(json.dumps({"status": r.json()["status"]}))
    elif cmd == "repair-create":
        who, model = sys.argv[2], sys.argv[3]
        tok = kc.login("reloop-customer-web", "customer.a" if who == "customer" else "customer.b", pw).access_token
        extra = {"urgency": sys.argv[4]} if len(sys.argv) > 4 else {}
        if len(sys.argv) > 5:
            extra["sector"] = sys.argv[5]            # secteur de l'équipement (ex. RAIL) : sert au rapprochement avec un réparateur partenaire
            extra["category"] = "MOTOR"
        r = httpx.post("http://127.0.0.1:8006/v1/repairs", json={"equipment_model": model, "symptom": "Fuite constatée (test)", **extra},
                       headers={**auth(tok), "Idempotency-Key": "e2e-" + uuid.uuid4().hex}, timeout=60)
        r.raise_for_status()
        print(json.dumps({"id": r.json()["id"], "status": r.json()["status"]}))
    elif cmd == "repair-assign":
        # contacte (CONTACTED) puis fait avancer l'intervention d'un dossier avec le premier réparateur éligible (compte commercial) : sert aux scénarios côté client
        rid, to = sys.argv[2], sys.argv[3]
        tok = kc.login("reloop-admin-web", "sales.demo", pw).access_token
        base = f"http://127.0.0.1:8006/v1/repairs/{rid}"
        if to == "CONTACTED":
            sug = httpx.get(f"{base}/repairer-suggestions", headers=auth(tok), timeout=30).json()["suggestions"]
            rep = sug[0]["repairer"]
            r = httpx.put(f"{base}/assignment", json={"repairer_id": rep["id"]}, headers=auth(tok), timeout=30)
            r.raise_for_status()
            print(json.dumps({"id": r.json()["id"], "name": rep["name"]}))
        else:
            r = httpx.put(f"{base}/assignment/status", json={"status": to}, headers=auth(tok), timeout=30)
            r.raise_for_status()
            print(json.dumps({"status": r.json()["status"]}))
    elif cmd == "repair-overdue":
        with pg_superuser() as c:
            c.autocommit = True
            c.execute("UPDATE repairs.repair_requests SET due_date = current_date - 3 WHERE id = %s", (sys.argv[2],))
        print(json.dumps({"id": sys.argv[2], "overdue": True}))
    elif cmd == "repair-status":
        tok = kc.login("reloop-admin-web", "admin.demo", pw).access_token
        r = httpx.get(f"http://127.0.0.1:8006/v1/repairs/{sys.argv[2]}", headers=auth(tok), timeout=30)
        r.raise_for_status()
        print(json.dumps({"status": r.json()["status"]}))
    elif cmd == "generate":
        gen = ROOT / "Backend" / "data" / "event-generator" / "generate.py"
        out = subprocess.run([sys.executable, str(gen), "--bootstrap", "127.0.0.1:19092", "--scenario", *sys.argv[2:]], capture_output=True, text=True, timeout=120)
        if out.returncode:
            raise SystemExit(out.stderr)
        print(out.stdout.strip().splitlines()[-1])
    elif cmd == "offers-setup":
        from common import pg_connect
        cm = kc.login("reloop-admin-web", "catalog.demo", pw).access_token
        sa = kc.service_token()["access_token"]
        ids = {k: make_product(cm, sa, name, price, 10) for k, name, price in (
            ("main", "E2E Remise principale", 10000), ("related", "E2E Remise accessoire", 999), ("extra", "E2E Remise complément", 2000))}
        with pg_connect("orders_owner") as c:      # insertion directe : publier par l'API remplacerait les offres de démonstration
            for offered, percent in ((ids["related"], 10), (ids["extra"], 20)):
                q(c, "INSERT INTO cross_sell_offers (trigger_product_id, offered_product_id, discount_percent, score, model_version, published_by) "
                     "VALUES (%s, %s, %s, 1, 'e2e', 'e2e')", (ids["main"], offered, percent))
            c.commit()
        print(json.dumps(ids))
    elif cmd == "offers-pair":
        tok = kc.login("reloop-customer-web", "customer.a", pw).access_token
        found = gql(tok, "{ products(filter:{lifecycle: PUBLISHED, status: ACTIVE}, sort: NAME_ASC, pageSize:100){ items{ productId name priceCents } } }", {})
        for p in sorted(found["products"]["items"], key=lambda x: -x["priceCents"]):
            r = httpx.get("http://127.0.0.1:18081/v1/recommendations/basket", params={"product_ids": p["productId"]}, headers=auth(tok), timeout=60)
            r.raise_for_status()
            hit = next((i for i in r.json()["items"] if i["discount_percent"]), None)
            if hit and not p["name"].startswith("E2E"):
                print(json.dumps({"trigger": p["productId"], "name": p["name"], "offered": hit["product_id"], "percent": hit["discount_percent"]}))
                break
        else:
            raise SystemExit("aucune remise affichable : lancer `python scripts/publish_offers.py`")
    elif cmd == "cleanup":
        purge_test_data()
        with pg_superuser() as c:          # alertes de test (clés LOW_STOCK:99… et *:TST-…), leurs incidents, historiques, notifications
            c.autocommit = True
            where = "alert_key LIKE 'LOW_STOCK:99______:%%' OR alert_key LIKE '%%:TST-%%'"      # produits à 8 chiffres seulement : 990500-990511 sont ceux du générateur (Kafka garde leurs événements)
            c.execute(f"DELETE FROM analytics.notification_outbox WHERE incident_id IN (SELECT id FROM analytics.alert_incidents WHERE {where})")
            c.execute(f"DELETE FROM analytics.alert_events WHERE incident_id IN (SELECT id FROM analytics.alert_incidents WHERE {where})")
            c.execute(f"DELETE FROM analytics.alert_incidents WHERE {where}")
            c.execute(f"DELETE FROM analytics.alerts WHERE {where}")
            c.execute(f"DELETE FROM analytics.alerts_shadow WHERE {where}")       # et la trace des moteurs (V10)
            c.execute("DELETE FROM analytics.notification_outbox WHERE subscription_id IN (SELECT id FROM analytics.alert_subscriptions WHERE email LIKE 'tst-%%@reloop.example')")
            c.execute("DELETE FROM analytics.alert_subscriptions WHERE email LIKE 'tst-%%@reloop.example'")
        print(json.dumps({"cleaned": True}))
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main()

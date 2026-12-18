"""Tests boîte noire des services Java : conteneurs Compose RÉELS, vrai Keycloak, vrai PostgreSQL.
Les jetons sont émis par Keycloak (Authorization Code + PKCE pour les utilisateurs, Client Credentials pour le compte de service)."""
import sys
from datetime import datetime, timezone
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[3]
for p in (ROOT / "tests" / "integration" / "auth", ROOT / "Backend" / "data" / "database"):
    sys.path.insert(0, str(p))

import kc  # noqa: E402
import run_guard  # noqa: E402  (tests/run_guard.py : verrou d'exécution et propriété des données)
from common import mongo_client, pg_connect, pg_superuser  # noqa: E402

CATALOG = "http://127.0.0.1:8004/v1/catalog/graphql"
ORDERS = "http://127.0.0.1:8001"
INVENTORY = "http://127.0.0.1:8002"
PAYMENT = "http://127.0.0.1:8003"


@pytest.fixture(scope="module")  # le jeton du compte de service ne vit que 5 min : un jeton de session expirerait en cours de suite
def tokens():
    pw = kc.seed_password()
    t = {
        "admin": kc.login("reloop-admin-web", "admin.demo", pw),
        "catalog_manager": kc.login("reloop-admin-web", "catalog.demo", pw),
        "analyst": kc.login("reloop-admin-web", "analyst.demo", pw),
        "logistics": kc.login("reloop-admin-web", "logistics.demo", pw),
        "sales": kc.login("reloop-admin-web", "sales.demo", pw),
        "customer": kc.login("reloop-customer-web", "customer.a", pw),
        "customer_b": kc.login("reloop-customer-web", "customer.b", pw),
        "courier": kc.login("reloop-admin-web", "courier.a", pw),
        "courier_b": kc.login("reloop-admin-web", "courier.b", pw),
    }
    out = {k: v.access_token for k, v in t.items()}
    out["service_account"] = kc.service_token()["access_token"]
    out["id_token"] = t["customer"].id_token
    return out


def auth(token):
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture(scope="session")
def su():
    with pg_superuser() as c:
        c.autocommit = True
        yield c


def q(conn, sql, params=None):
    with conn.cursor() as cur:
        cur.execute(sql, params)
        return cur.fetchall() if cur.description else None


_SINCE = {}


def _window_start():
    """Début de l'exécution à l'horloge de la base : seules les lignes créées DEPUIS ce début peuvent être supprimées dans les tables sans lien produit."""
    if "t" not in _SINCE:
        with pg_connect("orders_owner") as c:
            _SINCE["t"] = run_guard.db_window_start(q(c, "SELECT now()")[0][0])
    return _SINCE["t"]


def purge_test_data(residue_pattern=None, since_epoch=False):
    """Supprime les données de test que CETTE exécution possède (tests/run_guard.py), jamais celles d'une autre exécution ni d'un utilisateur :
    - produits `RL-TST-<exécution>-*` (et ceux d'une exécution ABANDONNÉE, prouvée par le registre), puis tout ce qui en dépend ;
    - tables sans lien produit (clients de test, réparations, clés d'idempotence, outbox) : lignes créées depuis le début de l'exécution seulement ;
    - plage d'identifiants 990000-990999 : réservée aux tests (produits sans fiche catalogue).
    Les données anciennes sans marque ne sont jamais supprimées ici : seul `scripts/test_residue.py --purge-legacy --yes` passe `residue_pattern` (tous les RL-TST-*)
    et `since_epoch` (toutes les lignes de test des tables sans lien produit)."""
    owned = run_guard.owned_run_ids()
    pattern = residue_pattern or run_guard.owned_sku_regex(owned)
    since = datetime(1970, 1, 1, tzinfo=timezone.utc) if since_epoch else _window_start()
    m = mongo_client("catalog_owner")
    try:
        ids = [d["product_id"] for d in m["reloop_catalog"].catalog.find({"sku": {"$regex": pattern}}, {"product_id": 1})]
    finally:
        m.close()
    ids = sorted(set(ids) | set(range(990000, 991000)))
    with pg_connect("orders_owner") as c:
        orders = [r[0] for r in q(c, "SELECT DISTINCT order_id FROM order_items WHERE product_id = ANY(%s)", (ids,))]
        orders += [r[0] for r in q(c, "SELECT id FROM orders WHERE NOT is_synthetic AND id >= 900000000 AND created_at >= %s", (since,))]
        orders = sorted(set(orders))
        q(c, "DELETE FROM cross_sell_offers WHERE trigger_product_id = ANY(%s) OR offered_product_id = ANY(%s)", (ids, ids))
        sids = [r[0] for r in q(c, "SELECT id FROM shipments WHERE order_id = ANY(%s)", (orders,))]
        q(c, "DELETE FROM delivery_incidents WHERE shipment_id = ANY(%s)", (sids,))
        q(c, "DELETE FROM shipment_events WHERE shipment_id = ANY(%s)", (sids,))
        q(c, "DELETE FROM shipment_lines WHERE shipment_id = ANY(%s)", (sids,))
        q(c, "DELETE FROM shipments WHERE order_id = ANY(%s)", (orders,))
        q(c, "DELETE FROM couriers WHERE display_name LIKE 'TST-COURIER-%%' AND NOT is_synthetic AND id NOT IN (SELECT courier_id FROM shipments WHERE courier_id IS NOT NULL)")
        q(c, "DELETE FROM order_status_history WHERE order_id = ANY(%s)", (orders,))
        q(c, "DELETE FROM saga_instances WHERE order_id = ANY(%s)", (orders,))
        q(c, "DELETE FROM order_items WHERE order_id = ANY(%s)", (orders,))
        q(c, "DELETE FROM orders WHERE id = ANY(%s)", (orders,))
        q(c, "DELETE FROM outbox_events WHERE NOT (payload ? 'synthetic') AND created_at >= %s", (since,))
        q(c, "DELETE FROM idempotency_keys WHERE created_at >= %s", (since,))
        q(c, "DELETE FROM customers WHERE NOT is_synthetic AND created_at >= %s", (since,))
        c.commit()
    with pg_connect("inventory_owner") as c:
        # Exemplaires de test (incrément 5) : l'historique et les contrôles sont immuables pour les SERVICES ; le propriétaire du schéma peut purger les données de test.
        units = [r[0] for r in q(c, "SELECT id FROM units WHERE product_id = ANY(%s)", (ids,))]
        repair_rids = [r[0] for r in q(c, "SELECT DISTINCT reservation_id FROM reservation_items i JOIN reservations r ON r.id = i.reservation_id "
                                           "WHERE r.repair_id IS NOT NULL AND i.product_id = ANY(%s)", (ids,))]
        q(c, "DELETE FROM unit_events WHERE unit_id = ANY(%s)", (units,))
        q(c, "DELETE FROM quality_checks WHERE unit_id = ANY(%s)", (units,))
        q(c, "DELETE FROM units WHERE id = ANY(%s)", (units,))
        rids = [r[0] for r in q(c, "SELECT id FROM reservations WHERE order_id = ANY(%s) OR (order_id >= 900000000 AND created_at >= %s)", (orders, since))] + repair_rids
        q(c, "DELETE FROM reservation_items WHERE reservation_id = ANY(%s) OR product_id = ANY(%s)", (rids, ids))
        q(c, "DELETE FROM reservations WHERE id = ANY(%s)", (rids,))
        q(c, "DELETE FROM stock_movements WHERE product_id = ANY(%s)", (ids,))
        q(c, "DELETE FROM stock WHERE product_id = ANY(%s)", (ids,))
        q(c, "DELETE FROM outbox_events WHERE NOT (payload ? 'synthetic') AND created_at >= %s", (since,))
        q(c, "DELETE FROM idempotency_keys WHERE created_at >= %s", (since,))
        c.commit()
    with pg_connect("payments_owner") as c:
        pids = [r[0] for r in q(c, "SELECT id FROM payments WHERE order_id = ANY(%s) OR (order_id >= 900000000 AND created_at >= %s)", (orders, since))]
        q(c, "DELETE FROM payment_attempts WHERE payment_id = ANY(%s)", (pids,))
        q(c, "DELETE FROM payments WHERE id = ANY(%s)", (pids,))
        q(c, "DELETE FROM outbox_events WHERE NOT (payload ? 'synthetic') AND created_at >= %s", (since,))
        q(c, "DELETE FROM idempotency_keys WHERE created_at >= %s", (since,))
        c.commit()
    with pg_connect("repairs_owner") as c:  # aucune donnée de démonstration dans repairs : on ne retire que les dossiers créés depuis le début de l'exécution
        reqs = [r[0] for r in q(c, "SELECT id FROM repair_requests WHERE created_at >= %s", (since,))]
        q(c, "DELETE FROM repair_events WHERE request_id = ANY(%s) OR occurred_at >= %s", (reqs, since))
        q(c, "DELETE FROM repair_assignments WHERE request_id = ANY(%s)", (reqs,))
        q(c, "DELETE FROM repair_proposals WHERE request_id = ANY(%s) OR created_at >= %s", (reqs, since))
        q(c, "DELETE FROM repair_requests WHERE id = ANY(%s)", (reqs,))
        q(c, "DELETE FROM repairers WHERE name LIKE 'RL-TST-%%' AND NOT synthetic AND id NOT IN (SELECT repairer_id FROM repair_assignments)")   # réparateurs créés par les tests (l'annuaire de démonstration est marqué synthétique)
        q(c, "DELETE FROM idempotency_keys WHERE created_at >= %s", (since,))
        q(c, "DELETE FROM outbox_events WHERE created_at >= %s", (since,))
        c.commit()
    m = mongo_client("catalog_owner")
    try:
        m["reloop_catalog"].catalog.delete_many({"sku": {"$regex": pattern}})
    finally:
        m.close()
    run_guard.mark_reclaimed(owned)


@pytest.fixture(scope="module", autouse=True)
def clean_before_and_after():
    purge_test_data()
    yield
    purge_test_data()

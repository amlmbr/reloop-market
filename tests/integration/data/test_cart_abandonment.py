"""Alerte « panier abandonné » (ADR-039) sur la vraie pile : orders-service → outbox → Kafka → Spark (curated) → règle → PostgreSQL → centre d'alertes.

Prouve, avec des clients FICTIFS (numéros ≥ 9 100 000, jamais un vrai client) :
  * chaîne RÉELLE : un panier signalé par l'API du service des commandes arrive dans `curated` avec le client PSEUDONYMISÉ et le nombre de lignes ;
  * règle : un panier laissé depuis 45 minutes est abandonné ; transformé en commande, vidé ou récent, il ne l'est pas ; un nouveau panier après une commande l'est ;
  * résolution : une commande passée ensuite éteint l'alerte (condition résolue, incident résolu) sans toucher aux autres ;
  * centre d'alertes : l'administration et l'analyse voient le type, la logistique non ; l'incident porte le pseudonyme, jamais l'identifiant du client.
En fin de test, chaque panier fictif est résolu par une commande puis les lignes d'alerte fictives sont supprimées : rien ne reste « actif » dans la vue d'ensemble."""
import json
import sys
import uuid
from datetime import datetime, timezone

import httpx
import pytest
from confluent_kafka import Producer

from conftest import GATEWAY, GENERATOR, KAFKA, analytics, generate, kc, pg_superuser, table, wait_until
from http_checks import TokenBook

sys.path.insert(0, str(GENERATOR.parents[1] / "streaming"))
sys.path.insert(0, str(GENERATOR.parent))
import generate as gen_module  # noqa: E402,F401
import pseudonym  # noqa: E402

INSIGHTS = "http://127.0.0.1:8005"
KEY = "cart-abandoned-test"


@pytest.fixture(scope="module")
def tokens():
    pw = kc.seed_password()
    login = lambda client, user: (lambda: kc.login(client, user, pw).access_token)      # redemandé par TokenBook si le jeton est expiré
    return TokenBook({name: login(client, user) for name, client, user in (
        ("admin", "reloop-admin-web", "admin.demo"), ("analyst", "reloop-admin-web", "analyst.demo"), ("logistics", "reloop-admin-web", "logistics.demo"),
        ("customer", "reloop-customer-web", "customer.a"))})


def incidents(token, **params):
    return httpx.get(f"{INSIGHTS}/v1/alert-incidents", params={"type": "CART_ABANDONED", "page_size": 100, **params}, headers={"Authorization": f"Bearer {token}"}, timeout=30)


def alerts_for(codes):
    return analytics("SELECT alert_key, subject, severity, message, active FROM alerts WHERE alert_type = 'CART_ABANDONED' AND subject = ANY(%s) ORDER BY alert_key", (list(codes),))


def order_for(customer: int) -> None:
    """Commande fictive du client, datée de maintenant : elle clôt tout panier qui la précède."""
    g = gen_module.Gen("cart" + uuid.uuid4().hex[:6], seed=customer)
    ev = g.event("order.created", f"order-{customer}", {"order_id": 970_000_000 + customer % 1_000_000, "customer_id": customer, "total_cents": 4900, "currency": "EUR", "items": []},
                 datetime.now(timezone.utc))
    p = Producer({"bootstrap.servers": KAFKA, "enable.idempotence": True, "acks": "all"})
    p.produce("reloop.orders.events", key=ev["aggregate_id"], value=json.dumps(ev, separators=(",", ":")).encode())
    assert p.flush(30) == 0


@pytest.fixture(scope="module")
def run():
    out = generate("--scenario", "carts", "--orders", "2")
    exp = out["expected"]
    yield {"abandoned": exp["abandoned_customers"], "kept": exp["not_abandoned_customers"],
           "codes": {c: pseudonym.customer_code(c) for c in exp["abandoned_customers"] + exp["not_abandoned_customers"]}}
    # nettoyage : tout panier fictif est clos par une commande, l'alerte se résout, puis les lignes fictives sont supprimées
    codes = [pseudonym.customer_code(c) for c in exp["abandoned_customers"]]
    for c in exp["abandoned_customers"]:
        order_for(c)
    try:
        wait_until(lambda: all(not r[4] for r in alerts_for(codes)), 180, 3, "alertes fictives résolues")
    finally:
        with pg_superuser() as c:
            c.execute("SET search_path = analytics")
            keys = [r[0] for r in c.execute("SELECT alert_key FROM alerts WHERE alert_type = 'CART_ABANDONED' AND subject = ANY(%s)", (codes,)).fetchall()]
            if keys:
                c.execute("DELETE FROM notification_outbox WHERE incident_id IN (SELECT id FROM alert_incidents WHERE alert_key = ANY(%s))", (keys,))
                c.execute("DELETE FROM alert_events WHERE incident_id IN (SELECT id FROM alert_incidents WHERE alert_key = ANY(%s))", (keys,))
                c.execute("DELETE FROM alert_incidents WHERE alert_key = ANY(%s)", (keys,))
                c.execute("DELETE FROM alerts WHERE alert_key = ANY(%s)", (keys,))
            c.commit()


def test_a_cart_reported_by_the_service_reaches_the_lake_for_a_pseudonymised_customer(tokens):
    units = 3000 + uuid.uuid4().int % 5000
    body = {"items": [{"product_id": 11, "quantity": units}]}
    sent = httpx.post(f"{GATEWAY}/v1/carts/activity", json=body, headers={"Authorization": f"Bearer {tokens['customer']}", "Idempotency-Key": "cart-" + uuid.uuid4().hex}, timeout=30)
    try:
        assert sent.status_code == 202, sent.text
        rows = wait_until(lambda: [r for r in table("curated", "events") if r["event_type"] == "cart.updated" and json.loads(r["payload"]).get("units") == units], 180, 3, "cart.updated dans curated")
        assert len(rows) == 1 and rows[0]["items_count"] == 1 and rows[0]["customer_code"].startswith("cus.") and rows[0]["aggregate_id"].startswith("cart:")
    finally:       # panier vidé : le client de démonstration ne doit pas finir en alerte au bout de 30 minutes
        assert httpx.post(f"{GATEWAY}/v1/carts/activity", json={"items": []}, headers={"Authorization": f"Bearer {tokens['customer']}", "Idempotency-Key": "cart-" + uuid.uuid4().hex}, timeout=30).status_code == 202


def test_only_abandoned_carts_raise_an_alert(run):
    want = {run["codes"][c] for c in run["abandoned"]}
    rows = wait_until(lambda: (lambda r: r if len(r) == len(run["abandoned"]) else None)(alerts_for(want)), 240, 3, "une alerte par panier abandonné")
    assert {r[1] for r in rows} == want and all(r[4] and r[2] == "WARNING" for r in rows)
    assert all(r[0].startswith(f"CART_ABANDONED:{r[1]}:") and "Panier abandonné" in r[3] and r[1] not in r[3] for r in rows)
    kept = [run["codes"][c] for c in run["kept"]]
    assert alerts_for(kept) == [], "transformé en commande, vidé ou récent : aucune alerte"


def test_the_alert_center_shows_the_incident_to_the_right_roles_with_the_pseudonym_only(run, tokens):
    want = {run["codes"][c] for c in run["abandoned"]}
    items = wait_until(lambda: (lambda r: r if {i["subject"] for i in r} >= want else None)(incidents(tokens["admin"]).json()["items"]), 120, 3, "incidents de paniers")
    mine = [i for i in items if i["subject"] in want]
    assert len(mine) == len(run["abandoned"]) and all(i["type"] == "CART_ABANDONED" and i["condition"] == "ACTIVE" and i["can_handle"] for i in mine)
    assert all(str(c) not in json.dumps(i) for i in mine for c in run["abandoned"]), "jamais l'identifiant du client dans le centre d'alertes"
    assert {i["subject"] for i in incidents(tokens["analyst"]).json()["items"]} >= want                      # l'analyse lit
    assert not any(i["subject"] in want for i in incidents(tokens["logistics"]).json().get("items", []))     # la logistique n'a pas ce type


def test_an_order_after_the_cart_resolves_that_alert_only(run):
    victim, others = run["abandoned"][0], run["abandoned"][1:]
    code = run["codes"][victim]
    order_for(victim)
    wait_until(lambda: (lambda r: r and not any(x[4] for x in r))(alerts_for([code])), 180, 3, "alerte résolue après la commande")
    assert all(r[4] for r in alerts_for([run["codes"][c] for c in others])), "les autres paniers restent abandonnés"
    resolved = analytics("SELECT resolved_at IS NOT NULL FROM alert_incidents WHERE alert_key LIKE %s", (f"CART_ABANDONED:{code}:%",))
    assert resolved and all(r[0] for r in resolved)

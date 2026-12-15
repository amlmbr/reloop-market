"""Alerte de saturation d'entrepôt (ADR-036) sur la vraie pile : Kafka, Spark, PostgreSQL, centre d'alertes, serveur de capture.

  * bornes EXACTES : 90 % pile n'est pas une saturation, une unité de plus en est une ; sévérité critique à l'entrepôt plein ; résolution quand on redescend à 90 % ;
  * événement dupliqué, événement ancien arrivé après un plus récent : aucune réouverture, état cohérent ; réapparition : nouvel incident ;
  * droits par rôle (la logistique traite, l'analyse lit, les autres ne voient rien) et e-mail reçu par le serveur de CAPTURE pour les bons destinataires ;
  * chemin RÉEL : le stock-service publie la capacité et l'occupation dans ses événements ; l'état retenu par le pipeline égale la vue `warehouse_occupancy` de son propre domaine.
Les entrepôts des essais de bornes sont SYNTHÉTIQUES (numéros ≥ 9 000 000, jamais un vrai entrepôt) et leurs lignes dérivées sont supprimées à la fin ; l'entrepôt réel de Lille n'est jamais nettoyé.
"""
import json
import random
import sys
import time
import uuid
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from confluent_kafka import Producer

from conftest import GENERATOR, KAFKA, analytics, kc, make_product, pg_superuser, services, wait_until
from http_checks import TokenBook

sys.path.insert(0, str(GENERATOR.parent))
import generate as gen_module  # noqa: E402

INSIGHTS = "http://127.0.0.1:8005"
MAILPIT = "http://127.0.0.1:18025"
CAPACITY = 1000
BASE = 9_000_000 + random.randint(0, 900_000) * 10          # entrepôts synthétiques de CETTE exécution


@pytest.fixture(scope="module")
def tokens():
    pw = kc.seed_password()
    login = lambda client, user: (lambda: kc.login(client, user, pw).access_token)      # redemandé par TokenBook si le jeton est expiré
    return TokenBook({name: login(client, user) for name, client, user in (
        ("admin", "reloop-admin-web", "admin.demo"), ("logistics", "reloop-admin-web", "logistics.demo"), ("analyst", "reloop-admin-web", "analyst.demo"),
        ("sales", "reloop-admin-web", "sales.demo"), ("catalog_manager", "reloop-admin-web", "catalog.demo"), ("customer", "reloop-customer-web", "customer.a"),
        ("courier", "reloop-admin-web", "courier.a"))} | {"service_account": lambda: kc.service_token()["access_token"]})


def api(method, path, token, **kw):
    return httpx.request(method, f"{INSIGHTS}{path}", headers={"Authorization": f"Bearer {token}"}, timeout=30, **kw)


def purge_synthetic():
    """Supprime UNIQUEMENT les lignes des entrepôts synthétiques (≥ 9 000 000) et des abonnements d'essai ; jamais un vrai entrepôt."""
    with pg_superuser() as c:
        c.execute("SET search_path = analytics")
        keys = [r[0] for r in c.execute("SELECT alert_key FROM alerts WHERE alert_key LIKE 'WAREHOUSE_SATURATION:9%%' AND split_part(alert_key, ':', 2)::bigint >= 9000000").fetchall()]
        if keys:
            c.execute("DELETE FROM notification_outbox WHERE incident_id IN (SELECT id FROM alert_incidents WHERE alert_key = ANY(%s))", (keys,))
            c.execute("DELETE FROM alert_events WHERE incident_id IN (SELECT id FROM alert_incidents WHERE alert_key = ANY(%s))", (keys,))
            c.execute("DELETE FROM alert_incidents WHERE alert_key = ANY(%s)", (keys,))
            c.execute("DELETE FROM alerts WHERE alert_key = ANY(%s)", (keys,))
        c.execute("DELETE FROM warehouse_status WHERE warehouse_id >= 9000000")
        c.execute("DELETE FROM notification_outbox WHERE subscription_id IN (SELECT id FROM alert_subscriptions WHERE email LIKE 'tst-sat-%%@reloop.example')")
        c.execute("DELETE FROM alert_subscriptions WHERE email LIKE 'tst-sat-%%@reloop.example'")
        c.commit()


@pytest.fixture(scope="module", autouse=True)
def cleanup_synthetic():
    yield
    purge_synthetic()


def send(warehouse: int, used: int, *, at: datetime | None = None, event_id: str | None = None, capacity: int = CAPACITY, product: int = 990700) -> str:
    """Publie UN mouvement synthétique portant l'état de l'entrepôt (comme le fait le stock-service) ; retourne l'identifiant d'événement."""
    g = gen_module.Gen("sat" + uuid.uuid4().hex[:6], seed=random.getrandbits(31))
    ev = g.event("stock.movement", f"stock-{product}-{warehouse}", {"movement_type": "RECEIPT", "product_id": product, "warehouse_id": warehouse, "quantity_delta": 100, "reserved_delta": 0,
                                                                    "warehouse_capacity_units": capacity, "warehouse_used_units": used}, at or datetime.now(timezone.utc))
    if event_id:
        ev["event_id"] = event_id
    producer = Producer({"bootstrap.servers": KAFKA, "enable.idempotence": True, "acks": "all"})
    producer.produce("reloop.inventory.events", key=ev["aggregate_id"], value=json.dumps(ev, separators=(",", ":")).encode())
    producer.flush(30)
    return ev["event_id"]


def status(warehouse: int):
    rows = analytics("SELECT used_units, saturated FROM warehouse_status WHERE warehouse_id = %s", (warehouse,))
    return rows[0] if rows else None


def alert(warehouse: int):
    rows = analytics("SELECT active, severity, message FROM alerts WHERE alert_key = %s", (f"WAREHOUSE_SATURATION:{warehouse}",))
    return rows[0] if rows else None


def incidents(warehouse: int):
    return analytics("SELECT id, engine, severity, resolved_at IS NOT NULL FROM alert_incidents WHERE alert_key = %s ORDER BY id", (f"WAREHOUSE_SATURATION:{warehouse}",))


def mails(query: str):
    return httpx.get(f"{MAILPIT}/api/v1/search", params={"query": query}, timeout=15).json().get("messages", [])


def subscribe(tokens, address: str):
    r = api("POST", "/v1/alert-subscriptions", tokens["admin"], json={"team": "logistics", "email": address, "alert_types": ["WAREHOUSE_SATURATION"], "min_severity": "WARNING"})
    assert r.status_code == 201, r.text


def test_the_exact_boundary_the_lifecycle_duplicates_ordering_and_reappearance(tokens):
    w = BASE + 1
    address = f"tst-sat-{uuid.uuid4().hex[:8]}@reloop.example"
    subscribe(tokens, address)
    t0 = datetime.now(timezone.utc)

    send(w, 899, at=t0)
    wait_until(lambda: status(w) == (899, False), 90, interval=1, what="état à 89,9 %")
    send(w, 900, at=t0 + timedelta(seconds=1))                                            # EXACTEMENT 90 %
    wait_until(lambda: status(w) == (900, False), 90, interval=1, what="état à 90,0 % : pas une saturation")
    assert alert(w) is None and incidents(w) == [], "90 % pile : aucune alerte"

    send(w, 901, at=t0 + timedelta(seconds=2))                                            # 90,1 %
    wait_until(lambda: alert(w) and alert(w)[0], 90, interval=1, what="alerte ouverte au-dessus de 90 %")
    active, severity, message = alert(w)
    assert severity == "WARNING" and "90,1 %" in message and f"Entrepôt {w}" in message
    inc = wait_until(lambda: incidents(w), 30, interval=1, what="incident ouvert")
    assert len(inc) == 1 and inc[0][1] == "SPARK" and inc[0][3] is False
    opened = wait_until(lambda: [m for m in mails(f"to:{address}") if "Saturation" in m["Subject"]], 90, interval=2, what="e-mail d'ouverture dans le serveur de capture")
    assert f"ALERT-{inc[0][0]}" in opened[0]["Subject"] and "Saturation d'entrepôt" in opened[0]["Subject"]

    dup = send(w, 902, at=t0 + timedelta(seconds=3))
    send(w, 902, at=t0 + timedelta(seconds=3), event_id=dup)                              # le MÊME événement rejoué
    wait_until(lambda: status(w) == (902, True), 90, interval=1, what="état à 90,2 %")
    assert len(incidents(w)) == 1, "un événement dupliqué ne rouvre rien"

    send(w, 1000, at=t0 + timedelta(seconds=4))                                           # entrepôt plein
    wait_until(lambda: alert(w) and alert(w)[1] == "CRITICAL", 90, interval=1, what="sévérité critique à l'entrepôt plein")
    assert len(incidents(w)) == 1 and incidents(w)[0][2] == "CRITICAL"

    send(w, 900, at=t0 + timedelta(seconds=5))                                            # retour à 90 % pile : la condition disparaît
    wait_until(lambda: alert(w) and alert(w)[0] is False, 90, interval=1, what="alerte résolue à 90 %")
    resolved = wait_until(lambda: [i for i in incidents(w) if i[3]], 30, interval=1, what="incident résolu")
    assert len(resolved) == 1
    kinds = [r[0] for r in analytics("SELECT kind FROM alert_events WHERE incident_id = %s ORDER BY id", (resolved[0][0],))]
    assert kinds[0] == "OPENED" and "SEVERITY_CHANGED" in kinds and kinds[-1] == "RESOLVED", kinds
    wait_until(lambda: len([m for m in mails(f"to:{address}") if f"ALERT-{resolved[0][0]}" in m["Subject"]]) >= 2, 90, interval=2, what="e-mail de résolution")

    send(w, 999, at=t0 + timedelta(seconds=1))                                            # événement ANCIEN arrivé après : ne doit rien rouvrir
    time.sleep(12)
    assert status(w) == (900, False) and len(incidents(w)) == 1, "un événement plus ancien que l'état retenu n'écrase rien"

    send(w, 950, at=t0 + timedelta(seconds=10))                                           # réapparition : NOUVEL incident
    wait_until(lambda: len(incidents(w)) == 2, 90, interval=1, what="nouvel incident à la réapparition")
    assert incidents(w)[0][3] is True and incidents(w)[1][3] is False


def test_rights_by_role_and_the_logistics_team_can_handle_it(tokens):
    w = BASE + 2
    send(w, 951, at=datetime.now(timezone.utc))
    inc = wait_until(lambda: incidents(w), 90, interval=1, what="incident de saturation")
    iid = inc[0][0]
    for role in ("admin", "logistics", "analyst"):
        r = api("GET", f"/v1/alert-incidents/{iid}", tokens[role])
        assert r.status_code == 200, (role, r.text)
    for role in ("sales", "catalog_manager", "customer", "courier"):
        assert api("GET", f"/v1/alert-incidents/{iid}", tokens[role]).status_code in (403, 404), role
    assert api("POST", f"/v1/alert-incidents/{iid}/acknowledge", tokens["analyst"]).status_code == 403, "l'analyse lit, elle n'agit pas"
    ack = api("POST", f"/v1/alert-incidents/{iid}/acknowledge", tokens["logistics"])
    assert ack.status_code == 200 and ack.json()["handling"] == "ACKNOWLEDGED" and ack.json()["condition"] == "ACTIVE", "acquitter ne répare rien"
    assert api("POST", f"/v1/alert-incidents/{iid}/dismiss", tokens["logistics"], json={"reason": "motif"}).status_code == 403, "la dérogation est réservée à l'administration"
    assert api("GET", f"/v1/alert-incidents/{iid}", tokens["logistics"]).json()["related"] == {"kind": "warehouse", "warehouse_id": w}


def test_events_without_a_warehouse_state_never_raise_or_clear_a_saturation(tokens):
    """Les anciens événements (sans capacité ni occupation) restent valides : ils ne créent aucun état d'entrepôt, donc aucune alerte, et n'en résolvent aucune."""
    w = BASE + 3
    g = gen_module.Gen("old" + uuid.uuid4().hex[:6], seed=random.getrandbits(31))
    ev = g.event("stock.movement", "stock-990701-%d" % w, {"movement_type": "RECEIPT", "product_id": 990701, "warehouse_id": w, "quantity_delta": 500, "reserved_delta": 0}, datetime.now(timezone.utc))
    producer = Producer({"bootstrap.servers": KAFKA, "acks": "all"})
    producer.produce("reloop.inventory.events", key=ev["aggregate_id"], value=json.dumps(ev).encode())
    producer.flush(30)
    wait_until(lambda: analytics("SELECT 1 FROM stock_levels WHERE product_id = 990701 AND warehouse_id = %s", (w,)), 90, interval=1, what="événement traité par Spark")
    assert status(w) is None and alert(w) is None


def test_real_stock_movements_carry_the_warehouse_state_and_it_equals_the_domain_view(tokens):
    """Chemin RÉEL : une réception passe par le stock-service, son outbox, Kafka et Spark. L'état retenu égale la vue `warehouse_occupancy` du domaine (même capacité, mêmes unités, même verdict)."""
    pid = make_product(tokens, "SATURATION LIL", 5000, 1)
    t0 = datetime.now(timezone.utc)
    httpx.post(f"{services.INVENTORY}/v1/inventory", json={"product_id": pid, "warehouse_id": 2, "quantity": 1},
               headers={**services.auth(tokens["service_account"]), "Idempotency-Key": "sat-" + uuid.uuid4().hex}, timeout=30).raise_for_status()
    wait_until(lambda: analytics("SELECT 1 FROM warehouse_status WHERE warehouse_id = 2 AND event_at >= %s", (t0 - timedelta(seconds=5),)), 120, interval=2, what="état de Lille publié par le pipeline")
    with pg_superuser() as c:
        domain = c.execute("SELECT capacity_units, used_units, status FROM inventory.warehouse_occupancy WHERE warehouse_id = 2").fetchone()
    cap, used, saturated = analytics("SELECT capacity_units, used_units, saturated FROM warehouse_status WHERE warehouse_id = 2")[0]
    assert (cap, used) == (domain[0], domain[1]), (cap, used, domain)
    assert saturated == (domain[2] == "SATURATION_PROCHE"), "même verdict que la vue du domaine"
    if saturated:
        wait_until(lambda: alert(2) and alert(2)[0], 60, interval=1, what="alerte réelle de saturation de Lille")

"""Alerte « panier abandonné » (ADR-039) : cycle de vie complet d'un client, sur la vraie pile.

  activation  → UNE seule occurrence malgré plusieurs évaluations du pipeline (une alerte déjà signalée n'est pas réécrite)
  acquittement par l'administration (le traitement humain ne change pas la condition)
  résolution d'une alerte DÉJÀ ACQUITTÉE (la condition passe à « résolue », le traitement reste « acquitté », l'historique garde les deux)
  nouvel abandon  → NOUVEL incident (nouvelle clé : le dernier ajout est postérieur à la commande), une occurrence, non acquitté ; l'ancien reste résolu.
Les événements sont datés dans le passé (une commande à -40 min, un panier à -35 min) : la règle des 30 minutes d'inactivité s'applique à l'horloge du pipeline ; un client fictif (≥ 9 400 000)."""
import json
import random
import sys
import time
import uuid
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from confluent_kafka import Producer

from conftest import GENERATOR, KAFKA, analytics, kc, pg_superuser, wait_until

sys.path.insert(0, str(GENERATOR.parents[1] / "streaming"))
import pseudonym  # noqa: E402

INSIGHTS = "http://127.0.0.1:8005"
CUSTOMER = 9_400_000 + random.randint(0, 500_000) * 10
RUN = uuid.uuid4().hex[:8]
NOW = datetime.now(timezone.utc)
EVALUATIONS_S = 75


def ago(minutes: float) -> datetime:
    return NOW - timedelta(minutes=minutes)


def event(etype: str, payload: dict, at: datetime) -> dict:
    aggregate = f"cart:{CUSTOMER}" if etype == "cart.updated" else f"order-{CUSTOMER}"
    return {"event_id": str(uuid.uuid4()), "event_type": etype, "schema_version": 1, "occurred_at": at.strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z",
            "aggregate_id": aggregate, "correlation_id": f"cartlife-{RUN}", "payload": {**payload, "synthetic": True, "run_id": f"cartlife-{RUN}"}}


def cart(items: int, at: datetime) -> dict:
    return event("cart.updated", {"customer_id": CUSTOMER, "items_count": items, "units": items * 2}, at)


def order(at: datetime) -> dict:
    return event("order.created", {"order_id": 940_000_000 + CUSTOMER % 1_000_000, "customer_id": CUSTOMER, "total_cents": 4900, "currency": "EUR", "items": []}, at)


def publish(*events: dict) -> None:
    p = Producer({"bootstrap.servers": KAFKA, "enable.idempotence": True, "acks": "all"})
    for e in events:
        p.produce("reloop.orders.events", key=e["aggregate_id"], value=json.dumps(e, separators=(",", ":")).encode())
    assert p.flush(30) == 0


CODE = pseudonym.customer_code(CUSTOMER)


def alert_rows():
    return analytics("SELECT alert_key, active, last_seen_at FROM alerts WHERE alert_type = 'CART_ABANDONED' AND subject = %s ORDER BY raised_at, alert_key", (CODE,))


def incident_rows():
    return analytics("SELECT id, occurrences, version, resolved_at IS NOT NULL, handling_state FROM alert_incidents WHERE alert_key LIKE %s ORDER BY id", (f"CART_ABANDONED:{CODE}:%",))


def kinds(incident_id: int) -> list[str]:
    return [r[0] for r in analytics("SELECT kind FROM alert_events WHERE incident_id = %s ORDER BY id", (incident_id,))]


@pytest.fixture(scope="module")
def admin():
    return {"Authorization": f"Bearer {kc.login('reloop-admin-web', 'admin.demo', kc.seed_password()).access_token}"}


@pytest.fixture(scope="module", autouse=True)
def cleanup():
    yield
    publish(order(datetime.now(timezone.utc)))
    try:
        wait_until(lambda: all(not a[1] for a in alert_rows()), 180, 3, "alertes fictives résolues")
    finally:
        with pg_superuser() as c:
            c.execute("SET search_path = analytics")
            keys = [r[0] for r in c.execute("SELECT alert_key FROM alerts WHERE alert_type = 'CART_ABANDONED' AND subject = %s", (CODE,)).fetchall()]
            if keys:
                c.execute("DELETE FROM notification_outbox WHERE incident_id IN (SELECT id FROM alert_incidents WHERE alert_key = ANY(%s))", (keys,))
                c.execute("DELETE FROM alert_events WHERE incident_id IN (SELECT id FROM alert_incidents WHERE alert_key = ANY(%s))", (keys,))
                c.execute("DELETE FROM alert_incidents WHERE alert_key = ANY(%s)", (keys,))
                c.execute("DELETE FROM alerts WHERE alert_key = ANY(%s)", (keys,))
            c.commit()


def test_the_whole_life_of_a_cart_alert(admin):
    # 1. activation, puis plusieurs évaluations : une seule occurrence, l'alerte n'est pas réécrite
    publish(cart(2, ago(45)))
    wait_until(lambda: alert_rows() and alert_rows()[0][1], 240, 3, "alerte du premier panier")
    (first,) = alert_rows()
    (i1,) = incident_rows()
    time.sleep(EVALUATIONS_S)
    assert alert_rows() == [first], "même alerte, même dernier passage : aucune réécriture pendant les évaluations suivantes"
    assert incident_rows() == [i1] and i1[1] == 1 and i1[2] == 0 and not i1[3] and i1[4] == "UNACKNOWLEDGED"

    # 2. l'administration acquitte : la condition ne change pas
    r = httpx.post(f"{INSIGHTS}/v1/alert-incidents/{i1[0]}/acknowledge", headers=admin, timeout=30)
    assert r.status_code == 200 and r.json()["handling"] == "ACKNOWLEDGED" and r.json()["condition"] == "ACTIVE"
    time.sleep(40)
    assert [a[1] for a in alert_rows()] == [True] and incident_rows()[0][1] == 1, "acquitter ne résout rien et n'ajoute aucune occurrence"

    # 3. une commande postérieure au panier résout une alerte DÉJÀ acquittée
    publish(order(ago(40)))
    wait_until(lambda: alert_rows() and not alert_rows()[0][1], 240, 3, "alerte résolue par la commande")
    detail = httpx.get(f"{INSIGHTS}/v1/alert-incidents/{i1[0]}", headers=admin, timeout=30).json()
    assert detail["condition"] == "RESOLVED" and detail["handling"] == "ACKNOWLEDGED", "condition résolue, traitement conservé"
    assert kinds(i1[0]) == ["OPENED", "ACKNOWLEDGED", "RESOLVED"], "l'historique garde l'ouverture, l'acquittement humain et la résolution du moteur, sans occurrence parasite"
    assert incident_rows()[0][1] == 1

    # 4. nouvel abandon : le client remplit son panier APRÈS cette commande puis l'abandonne
    publish(cart(1, ago(35)))
    wait_until(lambda: len(alert_rows()) == 2 and alert_rows()[1][1], 240, 3, "alerte du nouvel abandon")
    old, new = alert_rows()
    assert old[0] != new[0] and not old[1] and new[1], "nouvelle clé (nouveau dernier ajout) : l'ancienne alerte reste résolue"
    assert len(incident_rows()) == 2
    (j1, j2) = incident_rows()
    assert j1[0] == i1[0] and j1[3] and not j2[3] and j2[0] != i1[0], "le premier incident reste résolu, un NOUVEL incident est ouvert"
    assert j2[1] == 1 and j2[4] == "UNACKNOWLEDGED", "nouvelle occurrence, non acquittée : l'ancien acquittement ne se transmet pas"
    time.sleep(EVALUATIONS_S)
    assert incident_rows()[1][1] == 1 and incident_rows()[0][3], "toujours une seule occurrence pour le nouvel incident, ancien incident intact"
    assert kinds(j2[0]) == ["OPENED"]

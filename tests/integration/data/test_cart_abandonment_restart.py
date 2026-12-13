"""Alerte « panier abandonné » (ADR-039) : reprise après arrêt BRUTAL du pipeline.

La règle ne garde aucun état en mémoire : à chaque évaluation elle reconstruit les paniers depuis `curated` (source de vérité dédupliquée) et compare aux alertes déjà actives dans
PostgreSQL. Ce test le prouve : pendant l'arrêt (`docker kill`), une commande, un panier tardif et des doublons arrivent dans Kafka ; au redémarrage, l'état est reconstruit sans doublon
(chaque événement une seule fois dans `curated`), l'alerte déjà ouverte n'est ni rouverte ni renotifiée (même incident, une seule ouverture), l'alerte du client qui a commandé est résolue, et celle du
panier tardif apparaît. Clients FICTIFS (≥ 9 300 000)."""
import json
import random
import sys
import time
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from confluent_kafka import Producer

from conftest import GENERATOR, KAFKA, analytics, docker, pg_superuser, table, wait_until

sys.path.insert(0, str(GENERATOR.parents[1] / "streaming"))
import pseudonym  # noqa: E402

BASE = 9_300_000 + random.randint(0, 600_000) * 10
RUN = uuid.uuid4().hex[:8]
SPARK = "reloop-market-spark-streaming-1"
NOW = datetime.now(timezone.utc)
KEPT, ORDERED, LATE = BASE + 1, BASE + 2, BASE + 3


def ago(minutes: float) -> datetime:
    return NOW - timedelta(minutes=minutes)


def event(etype: str, customer: int, payload: dict, at: datetime, event_id: str | None = None) -> dict:
    aggregate = f"cart:{customer}" if etype == "cart.updated" else f"order-{customer}"
    return {"event_id": event_id or str(uuid.uuid4()), "event_type": etype, "schema_version": 1, "occurred_at": at.strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z",
            "aggregate_id": aggregate, "correlation_id": f"cartrst-{RUN}", "payload": {**payload, "synthetic": True, "run_id": f"cartrst-{RUN}"}}


def cart(customer: int, items: int, at: datetime, event_id: str | None = None) -> dict:
    return event("cart.updated", customer, {"customer_id": customer, "items_count": items, "units": items * 2}, at, event_id)


def order(customer: int, at: datetime) -> dict:
    return event("order.created", customer, {"order_id": 950_000_000 + customer % 1_000_000, "customer_id": customer, "total_cents": 4900, "currency": "EUR", "items": []}, at)


def publish(*events: dict) -> None:
    p = Producer({"bootstrap.servers": KAFKA, "enable.idempotence": True, "acks": "all"})
    for e in events:
        p.produce("reloop.orders.events", key=e["aggregate_id"], value=json.dumps(e, separators=(",", ":")).encode())
        p.poll(0)
    assert p.flush(30) == 0


def code(customer: int) -> str:
    return pseudonym.customer_code(customer)


def alerts_of(customer: int):
    return analytics("SELECT alert_key, active FROM alerts WHERE alert_type = 'CART_ABANDONED' AND subject = %s ORDER BY alert_key", (code(customer),))


def incidents_of(customer: int):
    return analytics("SELECT i.id, i.resolved_at IS NOT NULL, i.occurrences, (SELECT count(*) FROM alert_events e WHERE e.incident_id = i.id AND e.kind = 'OPENED') "
                     "FROM alert_incidents i WHERE i.alert_key LIKE %s ORDER BY i.id", (f"CART_ABANDONED:{code(customer)}:%",))


def curated_rows(event_id: str) -> int:
    return len([r for r in table("curated", "events") if r["event_id"] == event_id])


@pytest.fixture(scope="module", autouse=True)
def cleanup():
    yield
    for c in (KEPT, ORDERED, LATE):
        publish(order(c, datetime.now(timezone.utc)))
    codes = [code(c) for c in (KEPT, ORDERED, LATE)]
    try:
        wait_until(lambda: all(not a[1] for c in (KEPT, ORDERED, LATE) for a in alerts_of(c)), 240, 3, "alertes fictives résolues")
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


def test_after_a_hard_kill_the_state_is_rebuilt_without_duplicates_and_alerts_stay_correct():
    kept_cart, ordered_cart = str(uuid.uuid4()), str(uuid.uuid4())
    publish(cart(KEPT, 2, ago(45), kept_cart), cart(ORDERED, 1, ago(45), ordered_cart))
    wait_until(lambda: alerts_of(KEPT) and alerts_of(ORDERED) and alerts_of(KEPT)[0][1] and alerts_of(ORDERED)[0][1], 240, 3, "deux alertes ouvertes avant l'arrêt")
    time.sleep(35)                                                                                           # au moins une évaluation de plus : l'alerte reste à une occurrence
    before = {c: (alerts_of(c), incidents_of(c)) for c in (KEPT, ORDERED)}
    assert all(i[2] == 1 and i[3] == 1 for c in before for i in before[c][1]), "une seule ouverture et une seule occurrence avant l'arrêt"

    docker("kill", SPARK, check=False)                                                                       # arrêt BRUTAL
    late_cart = cart(LATE, 2, ago(40))
    publish(order(ORDERED, datetime.now(timezone.utc)),                                                     # le client commande pendant l'arrêt
            late_cart,                                                                                       # un panier abandonné arrive pendant l'arrêt
            cart(KEPT, 2, ago(45), kept_cart), cart(KEPT, 2, ago(45), kept_cart))                            # rejeu de l'événement déjà traité (doublons)
    time.sleep(3)
    docker("start", SPARK, check=False)                                                                      # sans effet si la politique de redémarrage l'a déjà relancé

    wait_until(lambda: curated_rows(late_cart["event_id"]) == 1, 300, 3, "reprise : événement reçu pendant l'arrêt dans curated")
    wait_until(lambda: alerts_of(LATE) and alerts_of(LATE)[0][1], 240, 3, "alerte du panier arrivé pendant l'arrêt")
    wait_until(lambda: alerts_of(ORDERED) and not alerts_of(ORDERED)[0][1], 240, 3, "alerte du client qui a commandé pendant l'arrêt résolue")
    time.sleep(75)                                                                                           # deux évaluations de plus : rien ne doit changer pour KEPT

    after_kept = (alerts_of(KEPT), incidents_of(KEPT))
    assert after_kept == before[KEPT], "alerte déjà ouverte : ni rouverte, ni dupliquée, ni renotifiée (même incident, une ouverture, une occurrence)"
    assert curated_rows(kept_cart) == 1 and curated_rows(ordered_cart) == 1 and curated_rows(late_cart["event_id"]) == 1, "chaque événement une seule fois, doublons du rejeu compris"
    (ordered_incident,) = incidents_of(ORDERED)
    assert ordered_incident[1] and ordered_incident[0] == before[ORDERED][1][0][0], "le MÊME incident est résolu (pas de nouvel incident)"
    assert len(alerts_of(LATE)) == 1 and len(incidents_of(LATE)) == 1 and incidents_of(LATE)[0][2:] == (1, 1)

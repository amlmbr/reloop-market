"""Alerte « panier abandonné » (ADR-039) : événements en retard, dans le désordre, en double ; ancienne commande ; alerte résolue qu'un événement tardif ne doit pas rouvrir.

La règle décide au TEMPS ÉVÉNEMENTIEL (`occurred_at`) et jamais à l'ordre d'arrivée dans Kafka. Clients FICTIFS (numéros ≥ 9 200 000), événements publiés directement dans Kafka
avec des dates précises. Les absences d'alerte sont constatées APRÈS que les événements sont arrivés dans `curated` et que le pipeline a évalué au moins deux fois (30 s chacune) :
une absence constatée avant n'aurait aucune valeur. En fin de test, chaque panier fictif est clos par une commande, puis les lignes d'alerte fictives sont supprimées."""
import json
import random
import sys
import time
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from confluent_kafka import Producer

from conftest import GENERATOR, KAFKA, analytics, pg_superuser, table, wait_until

sys.path.insert(0, str(GENERATOR.parents[1] / "streaming"))
import pseudonym  # noqa: E402

BASE = 9_200_000 + random.randint(0, 700_000) * 10
RUN = uuid.uuid4().hex[:8]
EVALUATIONS_S = 75            # deux évaluations du pipeline (période de 30 s) + marge
NOW = datetime.now(timezone.utc)


def ago(minutes: float) -> datetime:
    return NOW - timedelta(minutes=minutes)


def ev(etype: str, customer: int, payload: dict, at: datetime, event_id: str | None = None) -> dict:
    aggregate = f"cart:{customer}" if etype == "cart.updated" else f"order-{customer}"
    return {"event_id": event_id or str(uuid.uuid4()), "event_type": etype, "schema_version": 1, "occurred_at": at.strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z",
            "aggregate_id": aggregate, "correlation_id": f"cartord-{RUN}", "payload": {**payload, "synthetic": True, "run_id": f"cartord-{RUN}"}}


def cart(customer: int, items: int, at: datetime, event_id: str | None = None) -> dict:
    return ev("cart.updated", customer, {"customer_id": customer, "items_count": items, "units": items * 2}, at, event_id)


def order(customer: int, at: datetime) -> dict:
    return ev("order.created", customer, {"order_id": 960_000_000 + customer % 1_000_000, "customer_id": customer, "total_cents": 4900, "currency": "EUR", "items": []}, at)


def publish(*events: dict) -> None:
    p = Producer({"bootstrap.servers": KAFKA, "enable.idempotence": True, "acks": "all"})
    for e in events:
        p.produce("reloop.orders.events", key=e["aggregate_id"], value=json.dumps(e, separators=(",", ":")).encode())
        p.poll(0)
    assert p.flush(30) == 0


def code(customer: int) -> str:
    return pseudonym.customer_code(customer)


def alerts_of(customer: int):
    return analytics("SELECT alert_key, message, active FROM alerts WHERE alert_type = 'CART_ABANDONED' AND subject = %s ORDER BY alert_key", (code(customer),))


def incidents_of(customer: int):
    return analytics("SELECT id, resolved_at IS NOT NULL FROM alert_incidents WHERE alert_type = 'CART_ABANDONED' AND alert_key LIKE %s ORDER BY id", (f"CART_ABANDONED:{code(customer)}:%",))


def in_curated(*event_ids: str):
    wanted = set(event_ids)
    return len([r for r in table("curated", "events") if r["event_id"] in wanted]) == len(wanted)


C = {name: BASE + i * 10 for i, name in enumerate(("old_order", "same_second", "unordered", "emptied_first", "duplicates", "late_vs_resolved"))}
E = {"o_order": str(uuid.uuid4()), "o_cart": str(uuid.uuid4()), "s_order": str(uuid.uuid4()), "s_cart": str(uuid.uuid4()), "u_new": str(uuid.uuid4()), "u_old": str(uuid.uuid4()),
     "e_empty": str(uuid.uuid4()), "e_old": str(uuid.uuid4()), "d_cart": str(uuid.uuid4()), "l_cart": str(uuid.uuid4())}


@pytest.fixture(scope="module")
def injected():
    same = ago(40)
    publish(
        # 1. ancienne commande (il y a 50 min) puis nouveau panier (il y a 40 min) : le panier est abandonné
        ev("order.created", C["old_order"], {"order_id": 960_000_001, "customer_id": C["old_order"], "total_cents": 4900, "currency": "EUR", "items": []}, ago(50), E["o_order"]),
        cart(C["old_order"], 2, ago(40), E["o_cart"]),
        # 1b. commande et panier à la MÊME instant : la commande clôt le panier (pas d'alerte)
        ev("order.created", C["same_second"], {"order_id": 960_000_002, "customer_id": C["same_second"], "total_cents": 4900, "currency": "EUR", "items": []}, same, E["s_order"]),
        cart(C["same_second"], 2, same, E["s_cart"]),
        # 2. désordre : le panier le plus RÉCENT (2 lignes, -40 min) arrive AVANT le plus ancien (1 ligne, -50 min) ; l'ancien ne le remplace pas
        cart(C["unordered"], 2, ago(40), E["u_new"]),
        cart(C["unordered"], 1, ago(50), E["u_old"]),
        # 3. le vidage (-35 min) arrive AVANT le panier plein plus ancien (-45 min) : le client a bien vidé son panier, rien à signaler
        cart(C["emptied_first"], 0, ago(35), E["e_empty"]),
        cart(C["emptied_first"], 3, ago(45), E["e_old"]),
        # 4. doublons : le même événement trois fois
        cart(C["duplicates"], 1, ago(45), E["d_cart"]), cart(C["duplicates"], 1, ago(45), E["d_cart"]), cart(C["duplicates"], 1, ago(45), E["d_cart"]),
        # 5. phase 1 de l'alerte rouverte à tort : un panier abandonné
        cart(C["late_vs_resolved"], 2, ago(45), E["l_cart"]),
    )
    wait_until(lambda: in_curated(*E.values()), 240, 3, "les événements fictifs dans curated")
    yield
    for c in C.values():
        publish(order(c, datetime.now(timezone.utc)))
    codes = [code(c) for c in C.values()]
    try:
        wait_until(lambda: all(not a[2] for c in C.values() for a in alerts_of(c)), 180, 3, "alertes fictives résolues")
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


@pytest.fixture(scope="module")
def settled(injected):
    """Attend les alertes positives, puis deux évaluations de plus : les absences constatées ensuite sont significatives."""
    wait_until(lambda: all(alerts_of(C[k]) for k in ("old_order", "unordered", "duplicates", "late_vs_resolved")), 240, 3, "alertes attendues")
    time.sleep(EVALUATIONS_S)


def test_an_older_order_does_not_hide_a_newer_abandoned_cart_but_a_simultaneous_one_closes_it(settled):
    (row,) = alerts_of(C["old_order"])
    assert row[2] and row[0].startswith(f"CART_ABANDONED:{code(C['old_order'])}:")
    assert alerts_of(C["same_second"]) == [], "commande et panier au même instant : le panier est transformé"


def test_the_most_recent_cart_by_event_time_decides_not_the_arrival_order(settled):
    (row,) = alerts_of(C["unordered"])
    assert row[2] and "2 lignes" in row[1], "le panier de 2 lignes (le plus récent) fait foi, pas celui de 1 ligne arrivé après"
    assert alerts_of(C["emptied_first"]) == [], "un panier plein plus ancien, arrivé après le vidage, ne le fait pas oublier"


def test_a_duplicated_event_is_stored_counted_and_alerted_once(settled):
    assert len([r for r in table("curated", "events") if r["event_id"] == E["d_cart"]]) == 1
    assert len(alerts_of(C["duplicates"])) == 1 and len(incidents_of(C["duplicates"])) == 1
    # plusieurs évaluations ont eu lieu depuis l'ouverture : une alerte déjà signalée n'est PAS réécrite (sinon une « occurrence » s'ajouterait toutes les 30 s)
    assert analytics("SELECT occurrences, version FROM alert_incidents WHERE alert_key LIKE %s", (f"CART_ABANDONED:{code(C['duplicates'])}:%",)) == [(1, 0)]     # une occurrence, version initiale : jamais mis à jour depuis l'ouverture


def test_a_late_or_replayed_event_cannot_reopen_a_resolved_alert(settled):
    customer = C["late_vs_resolved"]
    (opened,) = alerts_of(customer)
    assert opened[2]
    publish(order(customer, datetime.now(timezone.utc)))                                                   # le client commande : alerte résolue
    wait_until(lambda: (lambda r: r and not r[0][2])(alerts_of(customer)), 180, 3, "alerte résolue par la commande")
    before = (alerts_of(customer), incidents_of(customer))
    late = cart(customer, 5, ago(44))                                                                        # événement TARDIF : plus ancien que la commande
    publish(late, cart(customer, 2, ago(45), E["l_cart"]))                                                   # + rejeu du panier d'origine (même event_id)
    wait_until(lambda: in_curated(late["event_id"]), 180, 3, "événement tardif dans curated")
    time.sleep(EVALUATIONS_S)
    assert (alerts_of(customer), incidents_of(customer)) == before, "ni nouvelle alerte, ni réouverture, ni nouvel incident"
    assert not any(a[2] for a in alerts_of(customer)) and all(i[1] for i in incidents_of(customer))
    assert len([r for r in table("curated", "events") if r["event_id"] == E["l_cart"]]) == 1

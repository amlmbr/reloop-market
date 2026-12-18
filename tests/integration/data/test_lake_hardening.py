"""Durcissement du lac (audit, chantiers 1, 2 et 4) sur la pile réelle, avec des identités FICTIVES (.invalid) :
  * l'enveloppe ne garde plus `cart:<id client>` (staging, curated, quarantaine) ; un message illisible ne garde aucun contenu ;
  * deux événements au même event_id mais au contenu différent : le premier fait foi, le second va en quarantaine (EVENT_ID_CONFLIT) ; un doublon identique n'est que compté ;
  * le front de progression avance après le traitement (curated_progress) ;
  * un trou d'offsets simulé est déclaré (ingest_gaps), jamais sauté en silence (test unitaire des offsets : Backend/data/streaming/tests/test_offsets.py)."""
import json
import re
import sys
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from confluent_kafka import Producer

from conftest import KAFKA, ROOT, table, wait_until

sys.path.insert(0, str(ROOT / "Backend" / "data" / "streaming"))
sys.path.insert(0, str(ROOT / "Backend" / "data" / "database"))
import pseudonym  # noqa: E402
from common import pg_superuser  # noqa: E402

RUN = uuid.uuid4().hex[:8]
CUSTOMER = 9000000 + int(RUN, 16) % 900000                       # identifiant fictif, long : sa présence en clair se repère sans ambiguïté


def event(etype, aggregate, payload, *, event_id=None, correlation=None):
    return {"event_id": event_id or str(uuid.uuid4()), "event_type": etype, "schema_version": 1,
            "occurred_at": (datetime.now(timezone.utc) - timedelta(minutes=30)).strftime("%Y-%m-%dT%H:%M:%S.000Z"),
            "aggregate_id": aggregate, "correlation_id": correlation or f"hard-{RUN}", "payload": {**payload, "synthetic": True, "run_id": f"hard-{RUN}"}}


def publish(topic, items):
    p = Producer({"bootstrap.servers": KAFKA})
    for key, value in items:
        p.produce(topic, key=key, value=value if isinstance(value, bytes) else json.dumps(value).encode())
    assert p.flush(30) == 0


@pytest.fixture(scope="module")
def injected():
    base = 991_000_000 + int(RUN, 16) % 900_000
    cart = event("cart.updated", f"cart:{CUSTOMER}", {"customer_id": CUSTOMER, "items_count": 2}, correlation=f"corr {RUN} alice.durcie@example.invalid")
    bad_cart = event("cart.updated", f"cart:{CUSTOMER}", {"customer_id": CUSTOMER})                       # invalide (items_count manquant) : quarantaine
    first = event("order.created", str(base), {"order_id": base, "customer_id": CUSTOMER + 1, "total_cents": 1000, "items": [{"product_id": 1}]})
    clash = event("order.created", str(base), {"order_id": base, "customer_id": CUSTOMER + 1, "total_cents": 9999, "items": [{"product_id": 1}]}, event_id=first["event_id"])     # même event_id, autre contenu
    twin = dict(first)                                                                                  # doublon IDENTIQUE
    unreadable = f"customer_id={CUSTOMER} alice.durcie@example.invalid {{{{ pas du json {RUN}".encode()
    publish("reloop.orders.events", [(cart["aggregate_id"], cart), (bad_cart["aggregate_id"], bad_cart), (str(base), first), (str(base), clash), (str(base), twin), ("illisible", unreadable)])
    wait_until(lambda: [r for r in table("curated", "events") if r["event_id"] == cart["event_id"]], 180, 3, "panier fictif dans curated")
    wait_until(lambda: [r for r in table("curated", "events") if r["event_id"] == first["event_id"]], 120, 3, "commande fictive dans curated")
    wait_until(lambda: [r for r in table("staging", "quarantine") if "EVENT_ID_CONFLIT" in json.dumps(r.get("reasons"), default=str)], 120, 3, "conflit en quarantaine")
    return {"cart": cart, "bad_cart": bad_cart, "first": first, "clash": clash, "base": base, "unreadable": unreadable}


def text(rows):
    return "\n".join(json.dumps(r, default=str, ensure_ascii=False) for r in rows)


def test_the_envelope_no_longer_carries_the_customer_identifier_in_any_zone(injected):
    cart = injected["cart"]
    code = pseudonym.customer_code(CUSTOMER)
    curated = [r for r in table("curated", "events") if r["event_id"] == cart["event_id"]]
    staging = [r for r in table("staging", "events_valid") if r["event_id"] == cart["event_id"]]
    quarantine = [r for r in table("staging", "quarantine") if injected["bad_cart"]["event_id"] in (r["value"] or "") or "cart:" in (r["value"] or "")]
    assert curated and staging
    for zone, rows in (("curated", curated), ("staging", staging)):
        assert rows[0]["aggregate_id"] == "cart:" + code, zone
        assert str(CUSTOMER) not in text(rows), f"identifiant client en clair en {zone}"
        assert "alice.durcie@example.invalid" not in text(rows), f"adresse en clair dans l'identifiant de corrélation en {zone}"
    assert curated[0]["customer_code"] == code, "le lien analytique (code du client) est conservé"
    mine = [r for r in quarantine if f"cart:{code}" in (r["value"] or "")]
    assert mine and str(CUSTOMER) not in text(mine)


def test_an_unreadable_message_keeps_no_content_in_quarantine(injected):
    rows = [r for r in table("staging", "quarantine") if "unreadable" in (r["value"] or "") and "keyed_digest" in (r["value"] or "")]
    assert rows, "ligne de diagnostic attendue"
    mine = [r for r in rows if json.loads(r["value"])["bytes"] == len(injected["unreadable"])]
    assert mine and str(CUSTOMER) not in text(mine) and "alice.durcie" not in text(mine) and RUN not in text(mine)
    assert re.fullmatch(r"[0-9a-f]{24}", json.loads(mine[0]["value"])["keyed_digest"])


def test_two_events_with_the_same_id_but_different_content_are_detected_not_deduplicated_arbitrarily(injected):
    first, base = injected["first"], injected["base"]
    kept = [r for r in table("curated", "events") if r["event_id"] == first["event_id"]]
    assert len(kept) == 1 and kept[0]["total_cents"] == 1000, "le premier arrivé fait foi"
    conflicts = [r for r in table("staging", "quarantine") if "EVENT_ID_CONFLIT" in json.dumps(r.get("reasons"), default=str) and str(base) in (r["value"] or "")]
    assert len(conflicts) == 1, "le contenu contradictoire est en quarantaine, une seule fois (le doublon identique n'y est pas)"
    # Un message n'est classé que dans UNE zone : le message en conflit ne doit pas rester aussi dans events_valid (sinon raw ≠ valides + quarantaine).
    key = lambda r: (r["topic"], r["kafka_partition"], r["kafka_offset"])  # noqa: E731
    in_valid = {key(r) for r in table("staging", "events_valid")}
    assert not [c for c in conflicts if key(c) in in_valid], "le message en conflit est écrit à la fois en valides et en quarantaine"


def test_the_processing_front_advances_after_the_batches_are_written(injected):
    with pg_superuser() as c:
        rows = c.execute("SELECT partition_id, next_offset FROM analytics.curated_progress WHERE topic = 'reloop.orders.events' ORDER BY 1").fetchall()
    assert rows and all(n > 0 for _, n in rows)
    with pg_superuser() as c:
        raw = dict(c.execute("SELECT partition_id, next_offset FROM analytics.ingest_offsets WHERE topic = 'reloop.orders.events'").fetchall())
    assert all(n <= raw.get(p, n) for p, n in rows), "le traitement ne dépasse jamais ce que raw a ingéré"

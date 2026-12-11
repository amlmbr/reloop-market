"""Consolidation Lambda (ADR-034, amendement) : vues provisoires de la couche rapide, recalcul batch depuis `curated`, absence de double comptage, correction tardive.

Trois rôles du batch (à ne pas confondre) :
  1. BOOTSTRAP HISTORIQUE : `spark-snapshot` calcule le niveau de départ de chaque clé jusqu'aux offsets de coupure ; le moteur rapide (Flink) en repart (tests de test_flink_alerts.py) ;
  2. RECALCUL BATCH : `spark-batch` et le rapport hebdomadaire recalculent depuis `curated` (source de vérité dédoublonnée) ; le batch fait foi ;
  3. CONSOLIDATION DES VUES PROVISOIRES : ce que la couche rapide a écrit (niveaux de stock, alertes, fenêtres) est confronté au recalcul complet ; tout écart est expliqué ou corrigé.
Ces tests prouvent, sur des événements réels dans Kafka : (a) un événement rejoué n'est compté qu'une fois, (b) une correction tardive (datée d'avant, arrivée après) modifie le niveau et l'alerte
comme il se doit, (c) la vue provisoire égale, clé par clé, le recalcul complet depuis l'historique.
"""
import json
import random
import time
import uuid
from datetime import datetime, timedelta, timezone

import pyarrow.dataset as ds
import pytest
from confluent_kafka import Producer

from conftest import GENERATOR, KAFKA, analytics, delta, wait_until
from test_flink_alerts import flink_ready, owner  # noqa: F401  (flink_ready : le job Flink tourne)

import sys
sys.path.insert(0, str(GENERATOR.parent))
import generate as gen_module  # noqa: E402

TOPIC = "reloop.inventory.events"
WAREHOUSE = 1


def publish(product: int, delta_qty: int, at: datetime, event_id: str | None = None) -> str:
    g = gen_module.Gen("lam" + uuid.uuid4().hex[:6], seed=random.getrandbits(31))
    ev = g.event("stock.movement", f"stock-{product}-{WAREHOUSE}", {"movement_type": "RECEIPT" if delta_qty > 0 else "ISSUE", "product_id": product, "warehouse_id": WAREHOUSE,
                                                                  "quantity_delta": delta_qty, "reserved_delta": 0}, at)
    if event_id:
        ev["event_id"] = event_id
    producer = Producer({"bootstrap.servers": KAFKA, "enable.idempotence": True, "acks": "all"})
    producer.produce(TOPIC, key=ev["aggregate_id"], value=json.dumps(ev, separators=(",", ":")).encode())
    producer.flush(30)
    return ev["event_id"]


def level(product: int):
    rows = analytics("SELECT on_hand, reserved, last_event_at FROM stock_levels WHERE product_id = %s AND warehouse_id = %s", (product, WAREHOUSE))
    return rows[0] if rows else None


def curated_rows(product: int) -> list[dict]:
    t = delta("curated", "events").to_pyarrow_dataset().to_table(columns=["event_id", "quantity_delta", "occurred_at"], filter=(ds.field("product_id") == product) & (ds.field("event_type") == "stock.movement"))
    return t.to_pylist()


def test_a_late_correction_and_a_replayed_event_are_each_counted_exactly_once():
    p = 991000 + random.randint(0, 8000)
    key = f"LOW_STOCK:{p}:{WAREHOUSE}"
    t0 = datetime.now(timezone.utc)
    e1 = publish(p, 50, t0)
    wait_until(lambda: level(p) and level(p)[0] == 50, 90, interval=1, what="réception initiale vue par la couche rapide")
    assert not analytics("SELECT 1 FROM alerts WHERE alert_key = %s AND active", (key,))
    e2 = publish(p, -47, t0 + timedelta(seconds=1))                                          # reste 3 : au plus le seuil (5)
    wait_until(lambda: analytics("SELECT severity FROM alerts WHERE alert_key = %s AND active", (key,)) == [("WARNING",)], 90, interval=1, what="alerte de stock bas ouverte")
    assert analytics("SELECT count(*), min(engine) FROM alert_incidents WHERE alert_key = %s", (key,)) == [(1, owner())]

    late = publish(p, 20, t0 - timedelta(days=5))                                            # CORRECTION TARDIVE : datée d'il y a 5 jours, arrivée maintenant
    wait_until(lambda: level(p)[0] == 23, 90, interval=1, what="la correction tardive est comptée")
    wait_until(lambda: analytics("SELECT active FROM alerts WHERE alert_key = %s", (key,)) == [(False,)], 90, interval=1, what="alerte résolue par la correction tardive")
    assert level(p)[2] >= t0 - timedelta(seconds=5), "la date du dernier événement ne recule pas : l'événement tardif n'est pas le plus récent"

    publish(p, 20, t0 - timedelta(days=5), event_id=late)                                    # le MÊME événement rejoué (reprise d'un producteur, rejeu d'un relais)
    publish(p, 1, t0 + timedelta(seconds=2))                                                 # témoin postérieur : prouve que le doublon, envoyé avant lui, a bien été traité
    wait_until(lambda: level(p)[0] == 24, 90, interval=1, what="événement témoin traité")
    assert level(p)[0] == 24 and level(p)[1] == 0, "le doublon n'a rien ajouté : 50 - 47 + 20 + 1"
    assert analytics("SELECT count(*) FROM alert_incidents WHERE alert_key = %s", (key,)) == [(1,)], "aucun nouvel incident : ni doublon ni réouverture"

    def enough():
        found = curated_rows(p)
        return found if len(found) >= 4 else None
    rows = wait_until(enough, 90, interval=2, what="événements dans la zone curated")
    ids = [r["event_id"] for r in rows]
    assert len(ids) == len(set(ids)) == 4 and {e1, e2, late} <= set(ids), "la zone de vérité contient chaque événement une seule fois (le doublon a été écarté)"
    assert sum(r["quantity_delta"] for r in rows) == 24 == level(p)[0], "le recalcul complet depuis curated égale la vue provisoire"


def test_the_provisional_stock_view_equals_the_full_batch_recompute_from_curated_for_every_key():
    """Consolidation : la vue provisoire `stock_levels` (mise à jour incrémentalement par micro-lots) égale, CLÉ PAR CLÉ, la somme recalculée de zéro depuis tout l'historique de `curated`.
    Si un redémarrage ou un rejeu avait compté un événement deux fois, une clé divergerait."""
    def compare():
        table = delta("curated", "events").to_pyarrow_dataset().to_table(columns=["product_id", "warehouse_id", "quantity_delta", "reserved_delta"], filter=ds.field("event_type") == "stock.movement")
        agg = table.group_by(["product_id", "warehouse_id"]).aggregate([("quantity_delta", "sum"), ("reserved_delta", "sum")]).to_pylist()
        batch = {(r["product_id"], r["warehouse_id"]): (r["quantity_delta_sum"], r["reserved_delta_sum"]) for r in agg}
        provisional = {(a, b): (c, d) for a, b, c, d in analytics("SELECT product_id, warehouse_id, on_hand, reserved FROM stock_levels")}
        apart = sorted(k for k in set(batch) | set(provisional) if batch.get(k) != provisional.get(k))
        return batch, apart

    batch, apart = compare()
    for _ in range(12):                                                                       # des événements encore en vol : on laisse le micro-lot finir
        if not apart:
            break
        time.sleep(10)
        batch, apart = compare()
    print(f"\n{len(batch)} clés comparées ; écarts : {len(apart)} {apart[:5]}")
    assert len(batch) > 1000
    assert not apart, f"vue provisoire différente du recalcul complet pour {len(apart)} clés, par exemple {apart[:5]}"

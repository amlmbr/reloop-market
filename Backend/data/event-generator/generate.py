#!/usr/bin/env python3
"""Générateur d'événements SYNTHÉTIQUES pour la plateforme de données (doublons, retards, invalides, pics).

Chaque événement porte `payload.synthetic = true` et un `correlation_id` « gen-<run_id>-… » : on peut donc les distinguer des événements
réels et les compter après coup. Le script imprime en dernière ligne un JSON « attendu » (événements uniques valides, doublons envoyés,
invalides, tardifs) que les tests comparent au contenu réel de `curated` et de `quarantine`.

  python generate.py --bootstrap 127.0.0.1:19092 --scenario chaos --orders 40 --seed 7
Scénarios : normal | chaos (doublons + tardifs + invalides) | peak (rafale de commandes dans UNE minute) | declines (refus de paiement en rafale)
            | lowstock (une référence synthétique passe sous le seuil) | restock (réception qui la rétablit : --product requis)
            | carts (paniers de clients SYNTHÉTIQUES : abandonnés, transformés en commande, vidés, actifs, rouverts ; --orders = nombre de clients par cas)
Sans --seed, la graine dépend du run_id : deux exécutions ne produisent JAMAIS les mêmes event_id (sinon le pipeline les écarterait comme doublons).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import sys
import time
import uuid
from collections import Counter
from datetime import datetime, timedelta, timezone

from confluent_kafka import Producer

TOPICS = {"orders": "reloop.orders.events", "inventory": "reloop.inventory.events", "payments": "reloop.payments.events"}
SYN_PRODUCTS = list(range(990500, 990512))  # plage réservée aux données de test : n'altère pas le stock réel
WAREHOUSES = [1, 2, 3]


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


class Gen:
    def __init__(self, run_id: str, seed: int):
        self.run_id = run_id
        self.rng = random.Random(seed)
        self.n = 0
        self.sent: list[tuple[str, str, bytes]] = []  # (topic, key, valeur)
        self.expected = Counter()
        self.invalid_kinds: Counter = Counter()
        self.order_seq = 980_000_000 + int(time.time()) % 1_000_000 * 10

    def event(self, etype: str, aggregate: str, payload: dict, occurred: datetime, version: int = 1) -> dict:
        self.n += 1
        return {"event_id": str(uuid.UUID(int=self.rng.getrandbits(128), version=4)), "event_type": etype, "schema_version": version,
                "occurred_at": iso(occurred), "aggregate_id": aggregate, "correlation_id": f"gen-{self.run_id}-{self.n}",
                "payload": {**payload, "synthetic": True, "run_id": self.run_id}}

    def emit(self, topic: str, ev: dict, *, late: bool = False) -> None:
        self.sent.append((TOPICS[topic], ev["aggregate_id"], json.dumps(ev, separators=(",", ":")).encode()))
        self.expected["valid_unique"] += 1
        self.expected[f"type:{ev['event_type']}"] += 1
        if late:
            self.expected["late"] += 1

    # --- familles d'événements -------------------------------------------------------------------------
    def order_flow(self, occurred: datetime, decline: bool | None = None, late: bool = False, customer: int | None = None) -> None:
        r = self.rng
        self.order_seq += 1
        oid = self.order_seq
        items = [{"product_id": r.choice(SYN_PRODUCTS), "quantity": r.randint(1, 3), "unit_price_cents": r.choice([2500, 4900, 12000])} for _ in range(r.randint(1, 3))]
        total = sum(i["quantity"] * i["unit_price_cents"] for i in items)
        self.emit("orders", self.event("order.created", f"order-{oid}", {"order_id": oid, "customer_id": customer if customer is not None else r.randint(1, 20), "total_cents": total, "currency": "EUR", "items": items}, occurred), late=late)
        wh = r.choice(WAREHOUSES)
        for i in items:
            self.emit("inventory", self.event("stock.movement", f"stock-{i['product_id']}-{wh}",
                                              {"movement_type": "RESERVATION", "product_id": i["product_id"], "warehouse_id": wh, "quantity_delta": 0, "reserved_delta": i["quantity"]},
                                              occurred + timedelta(milliseconds=50)), late=late)
        declined = r.random() < 0.15 if decline is None else decline
        pay = {"payment_id": str(uuid.UUID(int=r.getrandbits(128), version=4)), "order_id": oid, "attempt_no": 1, "amount_cents": total, "currency": "EUR", "provider": "SIMULATED"}
        if declined:
            self.emit("payments", self.event("payment.declined", f"order-{oid}", {**pay, "decline_reason": "insufficient_funds"}, occurred + timedelta(milliseconds=120)), late=late)
            for i in items:
                self.emit("inventory", self.event("stock.movement", f"stock-{i['product_id']}-{wh}",
                                                  {"movement_type": "RELEASE", "product_id": i["product_id"], "warehouse_id": wh, "quantity_delta": 0, "reserved_delta": -i["quantity"]},
                                                  occurred + timedelta(milliseconds=200)), late=late)
        else:
            self.emit("payments", self.event("payment.succeeded", f"order-{oid}", pay, occurred + timedelta(milliseconds=120)), late=late)

    def cart(self, customer: int, items: int, occurred: datetime) -> None:
        """État du panier d'un client (événement `cart.updated`, ADR-039) ; `items` = 0 : panier vidé."""
        self.emit("orders", self.event("cart.updated", f"cart:{customer}", {"customer_id": customer, "items_count": items, "units": items * 2}, occurred))

    def receipt(self, product: int, warehouse: int, qty: int, occurred: datetime) -> None:
        self.emit("inventory", self.event("stock.movement", f"stock-{product}-{warehouse}",
                                          {"movement_type": "RECEIPT", "product_id": product, "warehouse_id": warehouse, "quantity_delta": qty, "reserved_delta": 0}, occurred))

    def duplicate_some(self, rate: float) -> None:
        for topic, key, value in list(self.sent):
            if self.rng.random() < rate:
                self.sent.append((topic, key, value))  # même event_id, même contenu
                self.expected["duplicates_sent"] += 1

    def invalid_some(self, count: int, now: datetime) -> None:
        r = self.rng
        kinds = ["json", "no_event_id", "bad_type", "bad_date", "no_order_id", "negative_total", "future", "version0", "payload_string"]
        for i in range(count):
            kind = kinds[i % len(kinds)]
            ev = self.event("order.created", f"order-bad-{self.n}", {"order_id": 1, "customer_id": 1, "total_cents": 100, "items": []}, now)
            raw: bytes
            if kind == "json":
                raw = f'{{"event_id":"{self.run_id}-malformed", "event_type": "order.created", '.encode()
            else:
                if kind == "no_event_id": del ev["event_id"]
                elif kind == "bad_type": ev["event_type"] = "order.exploded"
                elif kind == "bad_date": ev["occurred_at"] = "hier soir"
                elif kind == "no_order_id": del ev["payload"]["order_id"]
                elif kind == "negative_total": ev["payload"]["total_cents"] = -5
                elif kind == "future": ev["occurred_at"] = iso(now + timedelta(hours=2))
                elif kind == "version0": ev["schema_version"] = 0
                elif kind == "payload_string": ev["payload"] = f"pas un objet ({self.run_id})"
                raw = json.dumps(ev, separators=(",", ":")).encode()
            self.sent.append((TOPICS["orders"], f"bad-{self.run_id}-{i}", raw))
            self.expected["invalid"] += 1
            self.invalid_kinds[kind] += 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--bootstrap", default="127.0.0.1:19092")
    ap.add_argument("--scenario", choices=["normal", "chaos", "peak", "declines", "lowstock", "restock", "carts"], default="normal")
    ap.add_argument("--orders", type=int, default=20)
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument("--product", type=int, default=None, help="référence synthétique pour lowstock / restock")
    ap.add_argument("--run-id", default=None)
    ap.add_argument("--rate", type=float, default=0, help="événements par seconde (0 = au plus vite)")
    a = ap.parse_args()

    run_id = a.run_id or uuid.uuid4().hex[:8]
    g = Gen(run_id, a.seed if a.seed is not None else int(run_id.encode().hex(), 16) % (2**31))
    now = datetime.now(timezone.utc)
    minute = now.replace(second=0, microsecond=0)  # les rafales tiennent dans UNE fenêtre d'agrégation d'une minute
    if a.scenario in ("normal", "chaos"):
        for i in range(a.orders):
            g.order_flow(now - timedelta(seconds=g.rng.randint(0, 120)))
    if a.scenario == "peak":
        for i in range(a.orders):
            g.order_flow(minute + timedelta(milliseconds=g.rng.randint(0, 20_000)), decline=False)
    if a.scenario == "declines":
        for i in range(a.orders):
            g.order_flow(minute + timedelta(milliseconds=g.rng.randint(0, 20_000)), decline=True)
    if a.scenario in ("lowstock", "restock") and a.product is None and a.scenario == "restock":
        ap.error("--product est requis pour restock")
    if a.scenario == "restock":
        g.receipt(a.product, 1, 20, now)
        g.expected["restocked_product"] = a.product
    if a.scenario == "lowstock":
        # Référence neuve à chaque exécution : le lac garde tout l'historique, un numéro réutilisé retrouvait un ancien stock (et aucune alerte).
        p = a.product or 10_000_000 + int(hashlib.sha256(run_id.encode()).hexdigest(), 16) % 1_000_000_000
        g.receipt(p, 1, 10, now)
        g.emit("inventory", g.event("stock.movement", f"stock-{p}-1", {"movement_type": "RESERVATION", "product_id": p, "warehouse_id": 1, "quantity_delta": 0, "reserved_delta": 8}, now + timedelta(seconds=1)))
        g.expected["low_stock_product"] = p
        g.expected["minute"] = iso(minute)
    if a.scenario == "carts":
        # Clients fictifs de cette exécution (numéros ≥ 9 100 000, jamais un vrai client). L'attente de « panier abandonné » est de 30 minutes : les dates sont passées.
        base = 9_100_000 + int(hashlib.sha256(run_id.encode()).hexdigest(), 16) % 800_000 * 10
        abandoned, kept = [], {"converted": [], "emptied": [], "active": [], "reopened": []}
        for i in range(max(1, a.orders)):
            c = base + i * 10
            g.cart(c + 1, 2, now - timedelta(minutes=45)); abandoned.append(c + 1)                                  # laissé depuis 45 minutes : abandonné
            g.cart(c + 2, 1, now - timedelta(minutes=50)); g.order_flow(now - timedelta(minutes=40), decline=False, customer=c + 2); kept["converted"].append(c + 2)   # commande ensuite : transformé
            g.cart(c + 3, 2, now - timedelta(minutes=60)); g.cart(c + 3, 0, now - timedelta(minutes=55)); kept["emptied"].append(c + 3)                        # vidé : pas abandonné
            g.cart(c + 4, 3, now - timedelta(minutes=2)); kept["active"].append(c + 4)                                                                         # récent : pas encore
            g.order_flow(now - timedelta(hours=2), decline=False, customer=c + 5); g.cart(c + 5, 1, now - timedelta(minutes=40))                                # nouveau panier après une commande : abandonné
            abandoned.append(c + 5); kept["reopened"].append(c + 5)
        g.expected["abandoned_customers"] = sorted(abandoned)
        g.expected["not_abandoned_customers"] = sorted(sum((v for k, v in kept.items() if k != "reopened"), []))
    if a.scenario == "chaos":
        for i in range(max(3, a.orders // 4)):  # événements tardifs : plus anciens que le watermark (10 min)
            g.order_flow(now - timedelta(minutes=g.rng.randint(30, 90)), late=True)
        g.duplicate_some(0.15)  # avant les invalides : seuls des événements VALIDES sont dupliqués (décompte attendu exact)
        g.invalid_some(max(9, a.orders // 3), now)

    producer = Producer({"bootstrap.servers": a.bootstrap, "enable.idempotence": True, "acks": "all", "linger.ms": 10})
    errors: list[str] = []

    def cb(err, _msg):
        if err:
            errors.append(str(err))

    for topic, key, value in g.sent:
        producer.produce(topic, key=key.encode(), value=value, headers=[("source", b"generator")], on_delivery=cb)
        producer.poll(0)
        if a.rate:
            time.sleep(1.0 / a.rate)
    producer.flush(30)
    if errors:
        print("ERREUR d'envoi :", errors[:3], file=sys.stderr)
        return 1
    g.expected["minute"] = iso(minute)
    summary = {"run_id": run_id, "scenario": a.scenario, "messages_sent": len(g.sent), "expected": dict(g.expected), "invalid_kinds": dict(g.invalid_kinds)}
    print(json.dumps(summary))
    return 0


if __name__ == "__main__":
    sys.exit(main())

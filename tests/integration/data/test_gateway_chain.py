"""Chaîne de traçabilité d'une action publique réalisée À TRAVERS NGINX, de l'identifiant de requête jusqu'à l'indicateur affiché :
identifiant de requête (NGINX) -> trace distribuée (Tempo) -> commande -> événement métier -> topic/partition/offset Kafka -> zone raw puis
curated (Delta) -> API Indicateurs (« orders_created »). Chaque maillon est vérifié séparément : un identifiant dans un journal n'est pas une trace.
Données propres à cette exécution (produit RL-TST-DATA-*, corrélateur et trace uniques) ; les anciens événements du lac ne sont jamais pris en compte."""
import json
import subprocess
import time
import uuid
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from conftest import GATEWAY, delta, make_product, services, table, wait_until

GW = "reloop-market-api-gateway-1"


def gw(tok, method, path, **kw):
    return httpx.request(method, GATEWAY + path, headers={"Authorization": f"Bearer {tok}", **kw.pop("headers", {})}, timeout=60, **kw)


def indicator(tok, name):
    return next(i for i in gw(tok, "GET", "/v1/dashboard/summary").json()["indicators"] if i["name"] == name)


def access_line(corr):
    out = subprocess.run(["docker", "logs", "--since", "5m", GW], capture_output=True, text=True, encoding="utf-8")
    for raw in (out.stdout + out.stderr).splitlines():
        if raw.startswith("{") and corr in raw:
            return json.loads(raw)
    return None


def test_one_public_order_is_traceable_from_the_request_id_to_the_displayed_indicator(tokens):
    pid = make_product(tokens, "CHAÎNE Pompe NGINX", 5000, 10)
    before = indicator(tokens["admin"], "orders_created")["value"]
    t0 = datetime.now(timezone.utc) - timedelta(seconds=30)
    corr = "chain-" + uuid.uuid4().hex[:10]
    trace_id, span_id = uuid.uuid4().hex, uuid.uuid4().hex[:16]
    r = gw(tokens["customer"], "POST", "/v1/orders", json={"items": [{"product_id": pid, "quantity": 2}]},
           headers={"Idempotency-Key": "chain-" + uuid.uuid4().hex, "X-Correlation-Id": corr, "traceparent": f"00-{trace_id}-{span_id}-01"})
    assert r.status_code == 201 and r.json()["status"] == "PAID"
    oid = r.json()["id"]
    assert r.headers["x-correlation-id"] == corr

    # 1. journal d'accès NGINX : identifiant de requête, identité vérifiée, destination, trace
    line = access_line(corr)
    assert line and line["route"] == "orders" and line["status"] == 201 and line["request_id"] and line["roles"] == "customer"
    assert line["trace_id"] == trace_id, "NGINX reprend le contexte W3C reçu (traceparent) : même identifiant de trace"

    # 2. trace distribuée réellement stockée (Tempo) : spans NGINX ET services, sous le même identifiant
    def tempo_services():
        res = subprocess.run(["docker", "exec", "reloop-market-grafana-1", "wget", "-qO-", f"http://tempo:3200/api/traces/{trace_id}"], capture_output=True, text=True, encoding="utf-8")
        if res.returncode != 0 or not res.stdout.startswith("{"):
            return None
        names = {a["value"]["stringValue"] for b in json.loads(res.stdout).get("batches", []) for a in b["resource"]["attributes"] if a["key"] == "service.name"}
        return names if {"api-gateway", "orders-service", "stock-service", "payment-service"} <= names else None
    names = wait_until(tempo_services, 120, 5, "trace de la requête dans Tempo")
    spans_note = sorted(names)

    # 3. événement métier : identifiant, corrélateur, topic / partition / offset Kafka, en zone curated (Delta)
    def curated_event():
        rows = [x for x in table("curated", "events") if x["order_id"] == oid and x["event_type"] == "order.created" and x["occurred_at"] >= t0]
        return rows or None
    ev = wait_until(curated_event, 150, 3, "order.created de la commande dans curated")
    assert len(ev) == 1
    e = ev[0]
    assert e["total_cents"] == 10000 and e["synthetic"] is False and e["correlation_id"] == corr, "le corrélateur de la requête NGINX traverse jusqu'au lac"

    # 4. le même message dans Kafka, à (topic, partition, offset)
    res = subprocess.run(["docker", "exec", "reloop-market-kafka-1", "/opt/kafka/bin/kafka-console-consumer.sh", "--bootstrap-server", "kafka:9092", "--topic", e["topic"],
                          "--partition", str(e["kafka_partition"]), "--offset", str(e["kafka_offset"]), "--max-messages", "1", "--timeout-ms", "20000"],
                         capture_output=True, text=True, encoding="utf-8", env={**__import__("os").environ, "MSYS_NO_PATHCONV": "1"})
    assert e["event_id"] in res.stdout, f"message absent de Kafka à {e['topic']}[{e['kafka_partition']}]@{e['kafka_offset']} : {res.stdout[:200]} {res.stderr[-200:]}"

    # 5. zone raw : même topic/partition/offset, enregistrement intact
    raw = [x for x in table("raw", "events") if x["topic"] == e["topic"] and x["kafka_partition"] == e["kafka_partition"] and x["kafka_offset"] == e["kafka_offset"]]
    assert len(raw) == 1 and e["event_id"] in (raw[0]["value"].decode() if isinstance(raw[0]["value"], bytes) else raw[0]["value"])

    # 6. version Delta lisible (journal de transactions) et indicateur affiché par l'API Indicateurs, à travers NGINX
    assert delta("curated", "events").version() >= 1 and delta("curated", "events").history(1)
    shown = wait_until(lambda: indicator(tokens["admin"], "orders_created")["value"] >= before + 1 and indicator(tokens["admin"], "orders_created"), 180, 5, "indicateur orders_created incrémenté")
    print(f"\nCHAÎNE : corr={corr} trace={trace_id} commande={oid} event_id={e['event_id']} kafka={e['topic']}[{e['kafka_partition']}]@{e['kafka_offset']} "
          f"spans={spans_note} delta_curated=v{delta('curated', 'events').version()} orders_created {before}->{shown['value']}")

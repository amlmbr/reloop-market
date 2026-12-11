"""Observabilité sur la pile RÉELLE : Prometheus, Grafana (tableaux de bord, alertes), OpenTelemetry -> Tempo.
Prérequis : profils core + data + observability, OTEL_ENABLED=true dans .env (traces)."""
import json
import os
import time
import uuid
from pathlib import Path

import httpx
import pytest

from conftest import GATEWAY, ROOT, docker, make_product, place_order, wait_until

PROM = f"http://127.0.0.1:{os.environ.get('PROMETHEUS_PORT', '19090')}"
GRAFANA = f"http://127.0.0.1:{os.environ.get('GRAFANA_PORT', '13000')}"
AUTH = (os.environ.get("GRAFANA_ADMIN_USER", "grafana_admin"), os.environ["GRAFANA_ADMIN_PASSWORD"])
DASHBOARDS = ROOT / "Backend" / "observability" / "grafana" / "dashboards"


def prom(query: str) -> list:
    r = httpx.get(f"{PROM}/api/v1/query", params={"query": query}, timeout=20)
    body = r.json()
    assert r.status_code == 200 and body["status"] == "success", (query, body)
    return body["data"]["result"]


def graf(path: str, **kw):
    return httpx.get(GRAFANA + path, auth=AUTH, timeout=30, **kw)


def test_every_scrape_target_is_up():
    targets = httpx.get(f"{PROM}/api/v1/targets", timeout=20).json()["data"]["activeTargets"]
    services = {t["labels"]["service"]: t["health"] for t in targets}
    assert {"orders-service", "stock-service", "payment-service", "api-gateway", "catalog-service", "insights-service",
            "outbox-relay", "kafka", "spark-streaming", "minio", "keycloak", "repairs-service", "gateway-auth-service", "otel-collector"} <= services.keys()
    assert {s: h for s, h in services.items() if h != "up"} == {}


def test_every_dashboard_query_is_valid_promql_and_key_series_exist(tokens):
    # du trafic réel pour que les taux aient au moins deux points
    for _ in range(5):
        httpx.get(f"{GATEWAY}/v1/warehouses", headers={"Authorization": f"Bearer {tokens['admin']}"}, timeout=20)
    time.sleep(25)
    exprs = []
    for f in DASHBOARDS.glob("*.json"):
        for p in json.loads(f.read_text(encoding="utf-8"))["panels"]:
            exprs += [(p["title"], t["expr"]) for t in p.get("targets", [])]        # un panneau de texte n'a pas de requête
    assert len(exprs) >= 20
    for title, expr in exprs:
        prom(expr)  # lève si la requête est invalide
    must_have = {"up": 'up{job!="prometheus"}', "retard Kafka": 'sum(kafka_topic_partition_current_offset{topic=~"reloop.*"}) - sum(reloop_pipeline_ingested_offset)',
                 "débit HTTP Java": 'sum by (service)(rate(http_server_requests_seconds_count{service="orders-service"}[2m]))',
                 "latence p95": 'histogram_quantile(0.95, sum by (le, service)(rate(http_server_requests_seconds_bucket{service="orders-service"}[5m])))',
                 "gateway NGINX : connexions": "nginx_connections_active",
                 "gateway NGINX : débit par route (spans)": 'sum by (span_name)(rate(traces_span_metrics_calls_total{service_name="api-gateway"}[2m]))',
                 "gateway NGINX : latence p95 (spans)": 'histogram_quantile(0.95, sum by (le)(rate(traces_span_metrics_duration_milliseconds_bucket{service_name="api-gateway"}[5m])))',
                 "gateway : décisions du validateur": "sum by (outcome)(rate(gwauth_decisions_total[2m]))",
                 "relais": "sum by (service)(outbox_relay_pending)", "signe de vie": "reloop_pipeline_age_seconds",
                 "MinIO": "minio_cluster_usage_total_bytes", "Spark": '{__name__=~"metrics_reloop_driver_spark_streaming_.*_processingRate_total_Value"}'}
    for name, expr in must_have.items():
        assert prom(expr), f"série absente pour « {name} » : {expr}"


def test_pipeline_lag_is_a_real_number_near_zero_when_the_pipeline_is_healthy():
    lag = float(prom('sum(kafka_topic_partition_current_offset{topic=~"reloop.*"}) - sum(reloop_pipeline_ingested_offset)')[0]["value"][1])
    assert 0 <= lag < 100, f"retard anormal : {lag}"
    assert float(prom('max(reloop_pipeline_age_seconds{pipeline="process"})')[0]["value"][1]) < 60


def test_grafana_has_datasources_dashboards_and_alert_rules():
    assert {d["name"] for d in graf("/api/datasources").json()} >= {"Prometheus", "Tempo"}
    titles = {d["title"] for d in graf("/api/search", params={"type": "dash-db"}).json()}
    assert {"ReLoop — Santé des services", "ReLoop — Flux de données"} <= titles
    rules = graf("/api/v1/provisioning/alert-rules").json()
    assert {r["uid"] for r in rules} >= {"reloop-service-down", "reloop-pipeline-lag", "reloop-pipeline-stalled", "reloop-http-5xx", "reloop-outbox-backlog"}
    assert graf("/api/datasources/uid/prometheus/health").json()["status"] == "OK"


def _alert_state(uid: str) -> str:
    groups = graf("/api/prometheus/grafana/api/v1/rules").json()["data"]["groups"]
    for g in groups:
        for r in g["rules"]:
            if r.get("uid") == uid:
                return r["state"]
    return "absent"


def test_stopping_a_service_turns_it_down_in_prometheus_and_fires_the_grafana_alert(tokens):
    docker("stop", "-t", "3", "reloop-market-payment-service-1")
    try:
        wait_until(lambda: any(r["value"][1] == "0" for r in prom('up{service="payment-service"}')), 60, 3, "payment-service marqué hors service par Prometheus")
        state = wait_until(lambda: _alert_state("reloop-service-down") in ("firing", "alerting") and "firing", 120, 5, "alerte « Service hors service » déclenchée")
        assert state == "firing"
    finally:
        docker("start", "reloop-market-payment-service-1")
    wait_until(lambda: all(r["value"][1] == "1" for r in prom('up{service="payment-service"}')), 120, 3, "retour de payment-service")
    wait_until(lambda: _alert_state("reloop-service-down") in ("normal", "inactive") and "ok", 120, 5, "alerte résolue")
    wait_until(lambda: httpx.get("http://127.0.0.1:8003/actuator/health/readiness", timeout=5).status_code == 200, 90, 3, "payment-service prêt")


def test_a_distributed_trace_crosses_gateway_orders_inventory_and_payment(tokens):
    pid = make_product(tokens, "OTEL Pompe trace", 4000, 10)
    corr = f"otel-{uuid.uuid4().hex[:10]}"
    r = httpx.post(f"{GATEWAY}/v1/orders", json={"items": [{"product_id": pid, "quantity": 1}]},
                   headers={"Authorization": f"Bearer {tokens['customer']}", "Idempotency-Key": "otel-" + uuid.uuid4().hex, "X-Correlation-Id": corr}, timeout=60)
    assert r.status_code == 201 and r.json()["status"] == "PAID"

    def services_of_latest_trace():
        q = '{ resource.service.name = "orders-service" && span.http.route = "/v1/orders" }'
        found = graf("/api/datasources/proxy/uid/tempo/api/search", params={"q": q, "limit": 20, "start": int(time.time()) - 600, "end": int(time.time()) + 60}).json()
        for t in found.get("traces", []):
            trace = graf(f"/api/datasources/proxy/uid/tempo/api/traces/{t['traceID']}").json()
            names = {a["value"]["stringValue"] for b in trace.get("batches", []) for a in b["resource"]["attributes"] if a["key"] == "service.name"}
            if {"api-gateway", "orders-service", "stock-service", "payment-service"} <= names:
                return names
        return None

    names = wait_until(services_of_latest_trace, 120, 5, "trace couvrant gateway, orders, inventory et payment dans Tempo")
    assert {"api-gateway", "orders-service", "stock-service", "payment-service"} <= names

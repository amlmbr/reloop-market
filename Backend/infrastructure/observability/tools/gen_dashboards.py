#!/usr/bin/env python3
"""Génère les tableaux de bord Grafana (JSON) et les règles d'alerte : une seule source lisible, JSON committé dans grafana/dashboards.
Toutes les requêtes portent sur des métriques RÉELLES collectées par Prometheus (rien n'est saisi à la main).
    python Backend/infrastructure/observability/tools/gen_dashboards.py
"""
import json
from pathlib import Path

import yaml

OUT = Path(__file__).resolve().parents[1] / "grafana"
DS = {"type": "prometheus", "uid": "prometheus"}
JAVA = 'service=~"orders-service|stock-service|payment-service"'
# API gateway NGINX : durée et statut par route dérivés des spans par le collecteur (spanmetrics) ; compteurs de connexions par nginx-prometheus-exporter.
GW = 'service_name="api-gateway"'


def target(expr, legend="", ref="A", instant=False):
    return {"datasource": DS, "expr": expr, "legendFormat": legend, "refId": ref, "instant": instant, "range": not instant}


def panel(pid, title, kind, x, y, w, h, targets, unit="short", desc="", thresholds=None, mappings=None):
    steps = thresholds or [{"color": "green", "value": None}]
    options = ({"legend": {"displayMode": "table", "placement": "bottom", "calcs": ["lastNotNull", "max"]}} if kind == "timeseries"
               else {"reduceOptions": {"calcs": ["lastNotNull"]}, "colorMode": "background", "textMode": "value_and_name"})
    return {"id": pid, "title": title, "type": kind, "description": desc, "datasource": DS, "gridPos": {"x": x, "y": y, "w": w, "h": h}, "targets": targets,
            "fieldConfig": {"defaults": {"unit": unit, "thresholds": {"mode": "absolute", "steps": steps}, "mappings": mappings or [],
                                         "color": {"mode": "palette-classic" if kind == "timeseries" else "thresholds"}}, "overrides": []},
            "options": options}


def dash(uid, title, panels, desc):
    return {"uid": uid, "title": title, "description": desc, "tags": ["reloop"], "timezone": "Europe/Paris", "schemaVersion": 39, "version": 1,
            "editable": False, "time": {"from": "now-30m", "to": "now"}, "refresh": "10s", "panels": panels, "templating": {"list": []},
            "annotations": {"list": []}}


UPDOWN = [{"type": "value", "options": {"0": {"text": "HORS SERVICE", "color": "red"}, "1": {"text": "OK", "color": "green"}}}]


def red_at(warn, crit):
    return [{"color": "green", "value": None}, {"color": "orange", "value": warn}, {"color": "red", "value": crit}]


services = dash("reloop-services", "ReLoop — Santé des services", [
    panel(1, "Services joignables (up)", "stat", 0, 0, 24, 5, [target('up{job!="prometheus"}', "{{service}}")], mappings=UPDOWN,
          thresholds=[{"color": "red", "value": None}, {"color": "green", "value": 1}], desc="1 = la dernière collecte Prometheus a réussi ; 0 = service injoignable."),
    panel(2, "Requêtes HTTP / s", "timeseries", 0, 5, 12, 8,
          [target(f"sum by (service)(rate(http_server_requests_seconds_count{{{JAVA}}}[1m]))", "{{service}}"),
           target("sum(rate(insights_http_requests_total[1m]))", "insights-service", "B"),
           target("sum(rate(catalog_http_requests_total[1m]))", "catalog-service", "C"),
           target(f"sum(rate(traces_span_metrics_calls_total{{{GW}}}[1m]))", "api-gateway (NGINX)", "D")], unit="reqps"),
    panel(3, "Latence p95 (s)", "timeseries", 12, 5, 12, 8,
          [target(f"histogram_quantile(0.95, sum by (le, service)(rate(http_server_requests_seconds_bucket{{{JAVA}}}[2m])))", "{{service}}"),
           target("histogram_quantile(0.95, sum by (le)(rate(insights_http_request_duration_seconds_bucket[2m])))", "insights-service", "B"),
           target("histogram_quantile(0.95, sum by (le)(rate(catalog_http_request_duration_seconds_bucket[2m])))", "catalog-service", "C"),
           target(f"histogram_quantile(0.95, sum by (le)(rate(traces_span_metrics_duration_milliseconds_bucket{{{GW}}}[2m]))) / 1000", "api-gateway (NGINX)", "D")], unit="s"),
    panel(4, "Erreurs serveur (5xx) / s", "timeseries", 0, 13, 12, 8,
          [target(f'sum by (service)(rate(http_server_requests_seconds_count{{{JAVA},status=~"5.."}}[1m]))', "{{service}}"),
           target('sum(rate(insights_http_requests_total{status=~"5.."}[1m]))', "insights-service", "B"),
           target('sum(rate(catalog_http_requests_total{status=~"5.."}[1m]))', "catalog-service", "C"),
           target(f'sum(rate(traces_span_metrics_calls_total{{{GW},http_status_code=~"5.."}}[1m]))', "api-gateway (NGINX)", "D")], unit="reqps"),
    panel(5, "Refus d'authentification et d'autorisation (401/403) / s", "timeseries", 12, 13, 12, 8,
          [target(f'sum by (service, status)(rate(http_server_requests_seconds_count{{{JAVA},status=~"401|403"}}[1m]))', "{{service}} {{status}}"),
           target(f'sum by (http_status_code)(rate(traces_span_metrics_calls_total{{{GW},http_status_code=~"401|403|429"}}[1m]))', "api-gateway {{http_status_code}}", "B")], unit="reqps"),
    panel(6, "Mémoire JVM utilisée (tas)", "timeseries", 0, 21, 12, 7, [target('sum by (service)(jvm_memory_used_bytes{area="heap"})', "{{service}}")], unit="bytes"),
    panel(7, "Créations de commande / min (POST /v1/orders reçus par le service commandes)", "timeseries", 12, 21, 12, 7,
          [target('sum(rate(http_server_requests_seconds_count{service="orders-service",method="POST",uri="/v1/orders"}[2m])) * 60', "POST /v1/orders")]),
    panel(8, "Gateway NGINX : connexions actives", "timeseries", 0, 28, 8, 7, [target("nginx_connections_active", "actives"), target("nginx_connections_waiting", "en attente", "B")],
          desc="stub_status via nginx-prometheus-exporter."),
    panel(9, "Gateway : décisions du validateur JWT / s", "timeseries", 8, 28, 8, 7,
          [target("sum by (outcome, reason)(rate(gwauth_decisions_total[1m]))", "{{outcome}} {{reason}}")], unit="reqps",
          desc="accepted = jeton valide ; rejected + motif (expired, signature, audience...) ; unavailable = clés JWKS injoignables (accès refusé par précaution)."),
    panel(10, "Gateway : durée de validation d'un jeton p95 (s)", "timeseries", 16, 28, 8, 7,
          [target("histogram_quantile(0.95, sum by (le)(rate(gwauth_validation_duration_seconds_bucket[2m])))", "p95 validateur")], unit="s",
          desc="Surcoût de la sous-requête auth_request, mesuré dans le validateur (hors réseau Docker local)."),
], "Disponibilité, trafic, latence et erreurs de chaque service (métriques Micrometer / prometheus_client) ; gateway NGINX : stub_status, spans, validateur JWT.")

data = dash("reloop-data", "ReLoop — Flux de données", [
    panel(1, "Retard du pipeline (messages Kafka non encore ingérés)", "stat", 0, 0, 6, 5,
          [target('sum(kafka_topic_partition_current_offset{topic=~"reloop.*"}) - sum(reloop_pipeline_ingested_offset)', "retard", instant=True)],
          thresholds=red_at(100, 1000), desc="Offset de fin Kafka − offset déjà copié dans la zone raw, toutes partitions."),
    panel(2, "Signe de vie du pipeline (s)", "stat", 6, 0, 6, 5, [target("max by (pipeline)(reloop_pipeline_age_seconds)", "{{pipeline}}", instant=True)], unit="s",
          thresholds=red_at(30, 60), desc="Secondes depuis le dernier déclenchement (lot vide compris) de chaque requête de streaming."),
    panel(3, "Événements non publiés (outbox)", "stat", 12, 0, 6, 5, [target("sum by (service)(outbox_relay_pending)", "{{service}}", instant=True)], thresholds=red_at(50, 200)),
    panel(4, "Qualité cumulée (pipeline « process »)", "stat", 18, 0, 6, 5, [target('reloop_pipeline_events{pipeline="process"}', "{{kind}}", instant=True)],
          desc="valid = nouveaux événements retenus ; invalid = en quarantaine ; duplicate = doublons écartés ; late = arrivés après la fenêtre."),
    panel(5, "Messages produits dans Kafka / s", "timeseries", 0, 5, 12, 8, [target('sum by (topic)(rate(kafka_topic_partition_current_offset{topic=~"reloop.*"}[1m]))', "{{topic}}")]),
    panel(6, "Messages ingérés par Spark (zone raw) / s", "timeseries", 12, 5, 12, 8, [target("sum by (topic)(rate(reloop_pipeline_ingested_offset[1m]))", "{{topic}}")]),
    panel(7, "Retard par topic", "timeseries", 0, 13, 12, 8,
          [target('sum by (topic)(kafka_topic_partition_current_offset{topic=~"reloop.*"}) - sum by (topic)(reloop_pipeline_ingested_offset)', "{{topic}}")]),
    panel(8, "Relais d'outbox : publiés / échecs par seconde", "timeseries", 12, 13, 12, 8,
          [target("sum by (service)(rate(outbox_relay_published_total[1m]))", "publiés {{service}}"),
           target("sum by (service)(rate(outbox_relay_failed_total[1m]))", "échecs {{service}}", "B")]),
    panel(9, "Spark : lignes traitées par seconde (par requête)", "timeseries", 0, 21, 12, 7,
          [target('{__name__=~"metrics_reloop_driver_spark_streaming_.*_processingRate_total_Value"}', "{{__name__}}")],
          desc="Métriques du driver Spark (spark.sql.streaming.metricsEnabled) : une série par requête de streaming."),
    panel(10, "MinIO : octets stockés (toutes zones)", "timeseries", 12, 21, 12, 7, [target("minio_cluster_usage_total_bytes", "stockage objet")], unit="bytes"),
], "Kafka, relais de l'outbox, pipeline Spark, zones MinIO : débit, retard, fraîcheur et qualité.")

(OUT / "dashboards").mkdir(parents=True, exist_ok=True)
for d in (services, data):
    (OUT / "dashboards" / f"{d['uid']}.json").write_text(json.dumps(d, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


def rule(uid, title, expr, threshold, wait, summary, severity):
    return {"uid": uid, "title": title, "condition": "C", "for": wait, "noDataState": "OK", "execErrState": "Error",
            "annotations": {"summary": summary}, "labels": {"severity": severity},
            "data": [
                {"refId": "A", "relativeTimeRange": {"from": 120, "to": 0}, "datasourceUid": "prometheus", "model": {"expr": expr, "instant": True, "refId": "A"}},
                {"refId": "B", "datasourceUid": "__expr__", "model": {"type": "reduce", "expression": "A", "reducer": "last", "refId": "B"}},
                {"refId": "C", "datasourceUid": "__expr__", "model": {"type": "threshold", "expression": "B", "refId": "C",
                                                                     "conditions": [{"evaluator": {"type": "gt", "params": [threshold]}}]}}]}


rules = {"apiVersion": 1, "groups": [{"orgId": 1, "name": "reloop", "folder": "ReLoop", "interval": "10s", "rules": [
    rule("reloop-service-down", "Service hors service", 'count(up{job!="prometheus"} == 0) or vector(0)', 0, "30s",
         "Au moins un service n'est plus joignable par Prometheus.", "critical"),
    rule("reloop-pipeline-lag", "Retard du pipeline de données",
         'sum(kafka_topic_partition_current_offset{topic=~"reloop.*"}) - sum(reloop_pipeline_ingested_offset)', 1000, "1m",
         "Plus de 1000 messages Kafka ne sont pas encore ingérés par Spark.", "warning"),
    rule("reloop-pipeline-stalled", "Pipeline de données bloqué", 'max(reloop_pipeline_age_seconds{pipeline="process"}) or vector(0)', 60, "30s",
         "Aucun signe de vie du pipeline Spark depuis plus de 60 s.", "critical"),
    rule("reloop-http-5xx", "Erreurs serveur", '(sum(rate(http_server_requests_seconds_count{status=~"5.."}[2m])) or vector(0)) + (sum(rate(traces_span_metrics_calls_total{service_name="api-gateway",http_status_code=~"5.."}[2m])) or vector(0))', 0.5, "1m",
         "Plus d'une erreur 5xx toutes les 2 s côté services Java.", "warning"),
    rule("reloop-outbox-backlog", "Événements bloqués dans l'outbox", "sum(outbox_relay_pending) or vector(0)", 100, "1m",
         "Plus de 100 événements attendent d'être publiés dans Kafka.", "warning")]}]}
(OUT / "provisioning" / "alerting").mkdir(parents=True, exist_ok=True)
(OUT / "provisioning" / "alerting" / "rules.yml").write_text(yaml.safe_dump(rules, allow_unicode=True, sort_keys=False), encoding="utf-8")
print("tableaux de bord et règles générés dans", OUT)

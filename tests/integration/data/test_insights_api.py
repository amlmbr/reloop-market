"""insights-service à travers la gateway, sur le VRAI pipeline : les indicateurs recoupent les tables analytics, les droits sont appliqués."""
import httpx
import pytest

from conftest import GATEWAY, analytics, generate, services, wait_until


def get(tokens, role, path, **params):
    headers = {"Authorization": f"Bearer {tokens[role]}"} if role else {}
    return httpx.get(GATEWAY + path, headers=headers, params=params, timeout=30)


def test_dashboard_endpoints_require_a_token_and_an_internal_role(tokens):
    for path in ("/v1/dashboard/summary", "/v1/dashboard/sales-series", "/v1/dashboard/pipeline", "/v1/alerts"):
        assert get(tokens, None, path).status_code == 401
        assert get(tokens, "customer", path).status_code == 403
        assert get(tokens, "sales", path).status_code == 403  # le commercial n'a pas accès aux indicateurs analytiques
        for role in ("admin", "analyst", "catalog_manager"):
            assert get(tokens, role, path).status_code == 200, (path, role)


def test_summary_counts_equal_the_analytics_tables(tokens):
    before = analytics("SELECT coalesce(sum(orders),0), coalesce(sum(revenue_cents),0) FROM sales_by_minute WHERE window_start >= now() - interval '744 hours'")[0]
    body = get(tokens, "analyst", "/v1/dashboard/summary", hours=744).json()
    after = analytics("SELECT coalesce(sum(orders),0), coalesce(sum(revenue_cents),0) FROM sales_by_minute WHERE window_start >= now() - interval '744 hours'")[0]
    ind = {i["name"]: i for i in body["indicators"]}
    assert all(i["available"] for i in ind.values() if i["name"] != "payment_decline_rate" or i["value"] is not None)
    assert before[0] <= ind["orders_created"]["value"] <= after[0] and before[1] <= ind["order_value"]["value"] <= after[1]
    assert ind["orders_created"]["value"] >= 70  # au moins le jeu de démonstration
    for i in ind.values():
        assert i["definition"] and i["period"]["from"] < i["period"]["to"] and i["source"]


def test_pipeline_status_exposes_freshness_and_quality_counters(tokens):
    body = get(tokens, "admin", "/v1/dashboard/pipeline").json()
    assert body["available"] is True and {"process", "windows", "stock"} <= body["pipelines"].keys()
    p = body["pipelines"]["process"]
    assert p["events_valid"] >= 566 and p["events_invalid"] >= 0 and p["events_duplicate"] >= 0 and p["events_late"] >= 0
    assert 0 <= p["age_seconds"] < 60 and p["stale"] is False, "le signe de vie du pipeline doit être récent même sans trafic"
    assert all(body["pipelines"][k]["stale"] is False for k in ("raw", "process", "windows", "stock"))


def test_alert_filter_and_validation(tokens):
    s = generate("--scenario", "lowstock")
    key = f"LOW_STOCK:{s['expected']['low_stock_product']}:1"
    wait_until(lambda: any(a["id"] == key for a in get(tokens, "analyst", "/v1/alerts", type="LOW_STOCK").json()), 120, what="alerte visible par l'API")
    alerts = get(tokens, "analyst", "/v1/alerts", type="LOW_STOCK").json()
    assert alerts and all(a["type"] == "LOW_STOCK" for a in alerts)
    mine = next(a for a in alerts if a["id"] == key)
    assert mine["severity"] == "WARNING" and mine["raised_at"]
    r = get(tokens, "analyst", "/v1/alerts", type="NOPE")
    assert r.status_code == 422 and r.json()["code"] == "VALIDATION_ERROR"
    low = get(tokens, "analyst", "/v1/dashboard/summary").json()["low_stock_products"]
    assert any(l["product_id"] == s["expected"]["low_stock_product"] and l["quantity_available"] == 2 for l in low) or len(low) == 20


def test_sales_series_is_hourly_and_bounded(tokens):
    rows = get(tokens, "analyst", "/v1/dashboard/sales-series", **{"from": "2026-10-10T00:00:00Z", "to": "2026-11-04T00:00:00Z"}).json()
    assert rows and all(r["hour"].endswith(("+00:00", "Z")) and r["orders"] > 0 for r in rows)
    assert rows == sorted(rows, key=lambda r: r["hour"])
    too_long = get(tokens, "analyst", "/v1/dashboard/sales-series", **{"from": "2025-01-01T00:00:00Z", "to": "2026-11-04T00:00:00Z"})
    assert too_long.status_code == 422


def test_metrics_endpoint_is_not_reachable_through_the_gateway(tokens):
    assert get(tokens, "admin", "/metrics").status_code in (401, 403, 404)
    assert get(tokens, "admin", "/v1/health/insights").json()["status"] == "UP"

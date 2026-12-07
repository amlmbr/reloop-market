"""Tests UNITAIRES d'insights-service : calcul des indicateurs (pur) et API (dépôt simulé, jetons signés avec une clé locale).
Le comportement contre PostgreSQL et le vrai pipeline est testé dans tests/integration/data."""
import time
from datetime import datetime, timedelta, timezone

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from app.services.indicators import build_indicators, default_range
from app.repositories.analytics_repository import Snapshot
from app.security import TokenValidator

ISS, AUD = "http://localhost:18080/realms/reloop", "reloop-api"
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
NOW = datetime(2026, 11, 3, 12, 0, tzinfo=timezone.utc)
START, END = NOW - timedelta(hours=24), NOW


def snap(**kw):
    base = dict(orders=10, order_value_cents=123456, pay_succeeded=8, pay_declined=2, pay_succeeded_cents=100000, low_stock_alerts=3,
                sales_updated_at=NOW, pipeline={"process": {"processed_at": NOW - timedelta(seconds=20), "heartbeat_at": NOW - timedelta(seconds=7), "last_batch_id": 4}})
    base.update(kw)
    return Snapshot(**base)


def by_name(inds):
    return {i["name"]: i for i in inds}


def test_every_indicator_has_definition_period_freshness_and_source():
    for i in build_indicators(snap(), START, END, NOW, 120):
        assert i["definition"] and i["period"]["from"] and i["period"]["to"] and i["source"]
        assert i["available"] is True and i["computed_at"]


def test_values_come_from_the_snapshot_only():
    d = by_name(build_indicators(snap(), START, END, NOW, 120))
    assert d["orders_created"]["value"] == 10 and d["order_value"]["value"] == 123456
    assert d["payment_decline_rate"]["value"] == 20.0 and d["low_stock_references"]["value"] == 3
    assert d["pipeline_lag"]["value"] == 7.0


def test_without_any_pipeline_run_nothing_is_presented_as_a_number():
    """Pipeline jamais exécuté => aucun chiffre (pas de 0 trompeur) : available=false, value=None pour chaque indicateur."""
    for i in build_indicators(snap(pipeline={}), START, END, NOW, 120):
        assert i["available"] is False and i["value"] is None and i["computed_at"] is None


def test_a_heartbeat_without_any_processed_batch_presents_no_number():
    """Le pipeline est vivant (signe de vie) mais n'a traité aucune donnée : aucun chiffre, mais le signe de vie est visible."""
    only_beat = {"process": {"processed_at": NOW, "heartbeat_at": NOW - timedelta(seconds=3), "last_batch_id": -1}}
    d = by_name(build_indicators(snap(pipeline=only_beat), START, END, NOW, 60))
    assert d["orders_created"]["available"] is False and d["pipeline_lag"]["value"] == 3.0


def test_decline_rate_is_unavailable_without_payments_but_counts_stay_zero():
    d = by_name(build_indicators(snap(pay_succeeded=0, pay_declined=0), START, END, NOW, 120))
    assert d["payment_decline_rate"]["available"] is False and d["payments_succeeded"]["value"] == 0


def test_range_validation():
    with pytest.raises(ValueError):
        default_range(NOW, NOW - timedelta(hours=1), 31)
    with pytest.raises(ValueError):
        default_range(NOW - timedelta(days=40), NOW, 31)
    assert default_range(None, NOW, 31)[0] == NOW - timedelta(hours=24)


class FakeRepo:
    def __init__(self):
        self.calls = []

    def ping(self):
        return True

    def snapshot(self, start, end):
        self.calls.append(("snapshot", start, end))
        return snap()

    def low_stock_lines(self, limit=20):
        return [{"product_id": 990500, "warehouse_id": 1, "on_hand": 10, "reserved": 8, "available": 2}]

    def sales_series(self, start, end):
        return [{"hour": NOW.replace(minute=0), "orders": 4, "revenue_cents": 9000}]

    def pipeline_status(self):
        return {"process": {"processed_at": datetime.now(timezone.utc), "heartbeat_at": datetime.now(timezone.utc), "last_batch_id": 3, "last_event_time": None, "events_valid": 5,
                            "events_invalid": 1, "events_duplicate": 2, "events_late": 0}}

    def ingest_offsets(self):
        return [{"topic": "reloop.orders.events", "partition_id": 0, "next_offset": 42}]

    def alerts(self, kind, limit=100):
        return [{"id": "LOW_STOCK:990500:1", "type": "LOW_STOCK", "severity": "WARNING", "raised_at": NOW, "message": "m", "subject": "990500/1"}]


def token(roles, **over):
    now = int(time.time())
    claims = {"iss": ISS, "aud": AUD, "sub": "u1", "exp": now + 300, "typ": "Bearer", "roles": roles, "preferred_username": "t"}
    claims.update(over)
    return jwt.encode(claims, KEY, algorithm="RS256", headers={"kid": "k"})


@pytest.fixture()
def client():
    v = TokenValidator(ISS, AUD, ["RS256"], leeway=0, key_resolver=lambda t: KEY.public_key())
    with TestClient(create_app(Settings(), v, FakeRepo())) as c:
        yield c


def get(client, path, roles=None, **kw):
    headers = {"Authorization": f"Bearer {token(roles)}"} if roles is not None else {}
    return client.get(path, headers=headers, **kw)


@pytest.mark.parametrize("path", ["/v1/dashboard/summary", "/v1/dashboard/sales-series", "/v1/dashboard/pipeline", "/v1/alerts"])
def test_authentication_and_roles(client, path):
    assert get(client, path).status_code == 401
    for role in ("customer", "sales"):
        r = get(client, path, [role])
        assert r.status_code == 403 and r.json()["code"] == "FORBIDDEN" and r.headers["content-type"].startswith("application/problem+json")
    for role in ("admin", "analyst", "logistics", "catalog_manager"):
        assert get(client, path, [role]).status_code == 200, role


def test_expired_or_foreign_token_is_401(client):
    r = client.get("/v1/alerts", headers={"Authorization": "Bearer " + token(["admin"], exp=int(time.time()) - 60)})
    assert r.status_code == 401


def test_summary_shape_matches_contract(client):
    body = get(client, "/v1/dashboard/summary", ["analyst"]).json()
    assert {"indicators", "low_stock_products"} <= body.keys()
    assert body["low_stock_products"][0]["quantity_available"] == 2 and body["low_stock_products"][0]["is_low"] is True


def test_alert_type_filter_is_validated(client):
    r = get(client, "/v1/alerts", ["admin"], params={"type": "NOPE"})
    assert r.status_code == 422 and r.json()["code"] == "VALIDATION_ERROR"


def test_sales_series_rejects_inverted_range(client):
    r = get(client, "/v1/dashboard/sales-series", ["admin"], params={"from": "2026-11-03T10:00:00Z", "to": "2026-11-03T09:00:00Z"})
    assert r.status_code == 422


def test_health_and_metrics_are_public_but_internal_routes_only(client):
    assert client.get("/health/live").json() == {"status": "UP"}
    assert client.get("/health/ready").json()["dependencies"] == {"postgresql": "UP"}
    text = client.get("/metrics").text
    assert "insights_http_requests_total" in text


def test_correlation_id_is_echoed(client):
    r = client.get("/v1/alerts", headers={"X-Correlation-Id": "abc-123"})
    assert r.status_code == 401 and r.headers["x-correlation-id"] == "abc-123" and r.json()["correlation_id"] == "abc-123"


def test_metrics_expose_pipeline_state_from_the_repository(client):
    text = client.get("/metrics").text
    assert 'reloop_pipeline_age_seconds{pipeline="process"}' in text
    assert 'reloop_pipeline_events{kind="invalid",pipeline="process"} 1.0' in text
    assert "reloop_pipeline_metrics_up 1.0" in text
    assert 'reloop_pipeline_ingested_offset{partition="0",topic="reloop.orders.events"} 42.0' in text

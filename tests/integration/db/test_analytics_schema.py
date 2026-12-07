"""Schéma analytics : droits minimaux par rôle (propriétaire / écrivain du pipeline / lecteur d'insights-service) et contraintes."""
import psycopg
import pytest

from common import pg_connect


def _try(role, sql, params=None):
    """Retourne None si la requête réussit, sinon le SQLSTATE (toujours annulée : aucun effet de bord)."""
    with pg_connect(role) as c:
        try:
            c.execute(sql, params)
            return None
        except psycopg.Error as e:
            return e.sqlstate
        finally:
            c.rollback()


def test_insights_service_can_only_read_analytics():
    assert _try("insights_svc", "SELECT count(*) FROM analytics.sales_by_minute") is None
    assert _try("insights_svc", "INSERT INTO analytics.alerts (alert_key, alert_type, severity, message, raised_at) VALUES ('x','LOW_STOCK','INFO','m',now())") == "42501"
    assert _try("insights_svc", "UPDATE analytics.alerts SET active = false") == "42501"
    assert _try("insights_svc", "DELETE FROM analytics.alerts") == "42501"


def test_pipeline_writer_can_upsert_but_never_delete_or_alter():
    assert _try("analytics_writer", "INSERT INTO analytics.alerts (alert_key, alert_type, severity, message, raised_at) VALUES ('t','LOW_STOCK','INFO','m',now())") is None
    assert _try("analytics_writer", "DELETE FROM analytics.alerts") == "42501"
    assert _try("analytics_writer", "CREATE TABLE analytics.x (a int)") == "42501"
    assert _try("analytics_writer", "DROP TABLE analytics.alerts") == "42501"


@pytest.mark.parametrize("role", ["insights_svc", "analytics_writer", "analytics_owner"])
def test_analytics_roles_cannot_read_other_services_data(role):
    for table in ("orders.orders", "orders.customers", "inventory.stock", "payments.payments"):
        assert _try(role, f"SELECT * FROM {table} LIMIT 1") == "42501", f"{role} ne doit pas lire {table}"


@pytest.mark.parametrize("role", ["orders_svc", "inventory_svc", "payments_svc"])
def test_business_services_cannot_read_analytics(role):
    assert _try(role, "SELECT * FROM analytics.alerts") == "42501"


def test_check_constraints_reject_bad_rows():
    assert _try("analytics_owner", "INSERT INTO analytics.alerts (alert_key, alert_type, severity, message, raised_at) VALUES ('c','NOPE','INFO','m',now())") == "23514"
    assert _try("analytics_owner", "INSERT INTO analytics.sales_by_minute (window_start, orders, revenue_cents, items) VALUES (now(), -1, 0, 0)") == "23514"
    assert _try("analytics_owner", "INSERT INTO analytics.ingest_offsets (topic, partition_id, next_offset) VALUES ('t', -1, 0)") == "23514"


def test_available_is_a_generated_column():
    assert _try("analytics_owner", "INSERT INTO analytics.stock_levels (product_id, warehouse_id, on_hand, reserved, available, last_event_at) VALUES (1,1,5,1,99,now())") in ("428C9", "42P10", "0A000")

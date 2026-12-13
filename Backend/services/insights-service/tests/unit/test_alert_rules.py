"""Règles pures du centre d'alertes : droits par type, report, condition et traitement distincts, objet concerné."""
from datetime import datetime, timedelta, timezone

from app.services.alert_rules import can_handle, can_override, condition, effective_handling, readable_types, related, validate_deferral

NOW = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)


def test_logistics_handles_stock_alerts_only_and_the_analyst_reads_everything_without_acting():
    assert can_handle({"logistics"}, "LOW_STOCK") and can_handle({"logistics"}, "WAREHOUSE_SATURATION")
    assert not can_handle({"logistics"}, "PAYMENT_FAILURE") and not can_handle({"logistics"}, "ORDER_SPIKE")
    assert all(can_handle({"admin"}, t) for t in ("LOW_STOCK", "WAREHOUSE_SATURATION", "PAYMENT_FAILURE", "ORDER_SPIKE", "CART_ABANDONED"))
    assert set(readable_types({"analyst"})) == {"LOW_STOCK", "WAREHOUSE_SATURATION", "PAYMENT_FAILURE", "ORDER_SPIKE", "CART_ABANDONED"}
    assert not any(can_handle({"analyst"}, t) for t in ("LOW_STOCK", "PAYMENT_FAILURE"))
    assert readable_types({"logistics"}) == ["LOW_STOCK", "WAREHOUSE_SATURATION"]
    for role in ("customer", "courier", "sales", "catalog_manager", "service_account"):
        assert readable_types({role}) == [], role


def test_abandoned_carts_follow_the_order_spike_policy():
    """ADR-039 : l'administration traite, l'analyse lit ; ni la logistique ni les ventes n'ont accès au centre d'alertes interne (inchangé) ; aucun lien inventé."""
    assert can_handle({"admin"}, "CART_ABANDONED") and not can_handle({"logistics"}, "CART_ABANDONED") and not can_handle({"sales"}, "CART_ABANDONED")
    assert "CART_ABANDONED" in readable_types({"analyst"}) and "CART_ABANDONED" not in readable_types({"logistics"})
    assert related("CART_ABANDONED", "cus.k1.0123456789abcdef01234567") is None


def test_only_the_administration_may_override():
    assert can_override({"admin"}) and not can_override({"logistics"}) and not can_override({"analyst"})


def test_the_condition_and_the_handling_are_two_separate_things():
    assert condition(None) == "ACTIVE" and condition(NOW) == "RESOLVED"
    assert effective_handling("ACKNOWLEDGED", None, NOW) == "ACKNOWLEDGED"        # acquitter ne dit rien de la condition
    assert effective_handling("DEFERRED", NOW + timedelta(hours=1), NOW) == "DEFERRED"
    assert effective_handling("DEFERRED", NOW - timedelta(seconds=1), NOW) == "UNACKNOWLEDGED"


def test_a_deferral_must_be_future_zoned_and_at_most_seven_days():
    assert validate_deferral(NOW + timedelta(hours=2), NOW) is None
    assert validate_deferral(NOW - timedelta(minutes=1), NOW) == "la date de report doit être dans le futur"
    assert validate_deferral(NOW + timedelta(days=8), NOW) == "report de 7 jours au plus"
    assert validate_deferral(datetime(2026, 12, 11, 12, 0), NOW) == "la date de report doit porter un fuseau horaire"


def test_the_related_object_is_never_invented():
    assert related("LOW_STOCK", "12/3") == {"kind": "stock", "product_id": 12, "warehouse_id": 3}
    assert related("LOW_STOCK", "abc") is None and related("LOW_STOCK", None) is None
    assert related("WAREHOUSE_SATURATION", "2") == {"kind": "warehouse", "warehouse_id": 2}
    assert related("PAYMENT_FAILURE", "2026-12-10T10:00") == {"kind": "orders"}

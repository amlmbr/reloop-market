"""Chiffre d'affaires mensuel : somme des jours couverts, jours manquants dits."""
import pytest

from app.services import monthly_revenue as m


def report(week, days, currency="EUR"):
    return {"id": 1, "week_label": week, "revision": 1, "currency": currency,
            "detail": {"daily": [{"day": d, "gross_cents": g, "refund_cents": 0, "net_cash_cents": g, "paid_orders": 1} for d, g in days]}}


def test_only_the_days_of_the_month_are_summed_and_missing_days_are_listed():
    out = m.aggregate("2026-12", [report("2026-W49", [("2026-11-30", 999), ("2026-12-01", 100), ("2026-12-02", 50)])])
    assert (out["gross_paid_cents"], out["paid_orders"], out["days_covered"], out["days_in_month"]) == (150, 2, 2, 31)
    assert out["complete"] is False and len(out["missing_days"]) == 29 and "2026-11-30" not in out["missing_days"]


def test_a_month_without_any_report_has_no_amount_rather_than_zero():
    out = m.aggregate("2026-02", [])
    assert out["gross_paid_cents"] is None and out["net_cash_cents"] is None and out["days_in_month"] == 28
    assert "2026-02-01;;;;" in m.to_csv(out)


def test_the_month_format_is_checked():
    with pytest.raises(ValueError):
        m.aggregate("2026-13", [])

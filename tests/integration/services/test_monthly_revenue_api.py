"""Chiffre d'affaires mensuel par la passerelle : droits, format du mois, cohérence avec les rapports hebdomadaires, export CSV."""
from datetime import date

from test_nginx_gateway import gw


def test_only_admin_and_analyst_read_it_and_the_month_is_checked(tokens):
    month = date.today().strftime("%Y-%m")
    for role in ("admin", "analyst"):
        assert gw(tokens[role], "GET", "/v1/reports/monthly-revenue", params={"month": month}).status_code == 200, role
    for role in ("sales", "logistics", "catalog_manager", "customer", "courier"):
        assert gw(tokens[role], "GET", "/v1/reports/monthly-revenue", params={"month": month}).status_code == 403, role
    assert gw(None, "GET", "/v1/reports/monthly-revenue", params={"month": month}).status_code == 401
    assert gw(tokens["analyst"], "GET", "/v1/reports/monthly-revenue", params={"month": "2026-13"}).status_code == 422


def test_the_total_is_the_sum_of_the_covered_days_and_missing_days_are_said(tokens):
    weekly = gw(tokens["analyst"], "GET", "/v1/reports/weekly-revenue", params={"page_size": 100}).json()["items"]
    month = (weekly[0]["week_start"] if weekly else date.today().isoformat())[:7]
    out = gw(tokens["analyst"], "GET", "/v1/reports/monthly-revenue", params={"month": month}).json()
    assert out["days_covered"] + len(out["missing_days"]) == out["days_in_month"]
    if out["days_covered"]:
        assert out["gross_paid_cents"] == sum(d["gross_cents"] for d in out["days"])
        assert out["net_cash_cents"] == out["gross_paid_cents"] - out["refunds_cents"]
    else:
        assert out["gross_paid_cents"] is None
    csv = gw(tokens["analyst"], "GET", "/v1/reports/monthly-revenue/file", params={"month": month})
    assert csv.status_code == 200 and csv.headers["content-type"].startswith("text/csv")
    assert len(csv.text.strip().splitlines()) == out["days_in_month"] + 1

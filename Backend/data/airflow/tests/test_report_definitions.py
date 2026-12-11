"""Conventions financières du rapport hebdomadaire : totaux, net, panier moyen, comparaison sans division par zéro, devises, empreinte."""
import copy
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "dags"))
from reloop_reporting import definitions as D  # noqa: E402

DAYS = [(date(2026, 12, 7) + timedelta(days=i)).isoformat() for i in range(7)]


def metrics(**over):
    base = {
        "by_provider": [
            {"currency": "EUR", "provider": "SIMULATED", "gross_cents": 30000, "gross_count": 3, "refund_cents": 5000, "refund_count": 1},
            {"currency": "EUR", "provider": "STRIPE", "gross_cents": 10000, "gross_count": 1, "refund_cents": 0, "refund_count": 0},
        ],
        "by_day": [
            {"day": DAYS[0], "currency": "EUR", "gross_cents": 25000, "refund_cents": 0, "paid_orders": 3},
            {"day": DAYS[2], "currency": "EUR", "gross_cents": 15000, "refund_cents": 5000, "paid_orders": 1},
        ],
        "sales": [{"currency": "EUR", "sales_cents": 38000}],
        "paid_orders": [{"currency": "EUR", "n": 4}],
        "created_orders": [{"currency": "EUR", "n": 5}],
        "declined": [{"currency": "EUR", "n": 2}],
        "quality": {"duplicate_payments": 1, "duplicate_refunds": 0, "late_events": 2, "quarantined_events": 4, "synthetic_excluded": 9,
                    "orphan_payments": 0, "refunds_without_payment": 0, "amount_mismatch": 0, "over_refunded_orders": 0},
        "pilotage": {"repairs": {"requested": 3, "completed": 1, "cancelled": 0}, "low_stock_raised_in_week": 6, "snapshot": {"active_low_stock": 10, "critical_low_stock": 2},
                     "deliveries": {"available": False, "reason": "aucun événement de livraison"}},
    }
    base.update(over)
    return base


def previous(gross=20000, refunds=0, sales=20000, orders=2):
    return {"week_label": "2026-W49", "gross_paid_cents": gross, "refunds_cents": refunds, "net_cash_cents": gross - refunds, "sales_cents": sales, "paid_orders": orders}


def test_gross_refunds_net_and_average_basket():
    r = D.assemble("2026-W50", DAYS, metrics())
    assert (r["gross_paid_cents"], r["refunds_cents"], r["net_cash_cents"]) == (40000, 5000, 35000)
    assert r["paid_orders"] == 4 and r["created_orders"] == 5 and r["declined_attempts"] == 2
    assert r["avg_basket_cents"] == 10000
    assert r["sales_cents"] == 38000, "ventes (commandes créées et payées) et encaissements nets sont deux chiffres distincts"
    assert r["currency"] == "EUR"


def test_the_net_always_equals_gross_minus_refunds():
    r = D.assemble("2026-W50", DAYS, metrics(by_provider=[{"currency": "EUR", "provider": "SIMULATED", "gross_cents": 100, "gross_count": 1, "refund_cents": 250, "refund_count": 1}]))
    assert r["net_cash_cents"] == r["gross_paid_cents"] - r["refunds_cents"] == -150


def test_every_local_day_is_present_even_with_no_activity():
    r = D.assemble("2026-W50", DAYS, metrics())
    daily = r["detail"]["daily"]
    assert [d["day"] for d in daily] == DAYS
    assert daily[1] == {"day": DAYS[1], "gross_cents": 0, "refund_cents": 0, "net_cash_cents": 0, "paid_orders": 0}
    assert sum(d["gross_cents"] for d in daily) == r["gross_paid_cents"]
    assert sum(d["net_cash_cents"] for d in daily) == r["net_cash_cents"]


def test_an_empty_week_has_no_average_basket_and_no_division_by_zero():
    empty = metrics(by_provider=[], by_day=[], sales=[], paid_orders=[], created_orders=[], declined=[])
    r = D.assemble("2026-W50", DAYS, empty, previous())
    assert r["gross_paid_cents"] == 0 and r["avg_basket_cents"] is None
    assert r["detail"]["comparison"]["gross_paid_cents"]["percent"] == -100.0


def test_comparison_with_a_zero_previous_week_is_undefined_not_zero_percent():
    r = D.assemble("2026-W50", DAYS, metrics(), previous(gross=0, refunds=0, sales=0, orders=0))
    c = r["detail"]["comparison"]["gross_paid_cents"]
    assert c["percent"] is None and c["undefined_reason"] == "semaine précédente à zéro" and c["delta"] == 40000


def test_comparison_percentages():
    r = D.assemble("2026-W50", DAYS, metrics(), previous(gross=20000))
    assert r["detail"]["comparison"]["gross_paid_cents"]["percent"] == 100.0
    assert D.percent_change(50, 100) == -50.0 and D.percent_change(1, 3) == -66.67 and D.percent_change(5, 0) is None and D.percent_change(None, 4) is None


def test_without_a_previous_week_the_comparison_says_so():
    assert D.assemble("2026-W50", DAYS, metrics())["detail"]["comparison"]["available"] is False


def test_other_currencies_are_listed_apart_and_never_added():
    m = metrics()
    m["by_provider"].append({"currency": "USD", "provider": "STRIPE", "gross_cents": 99999, "gross_count": 1, "refund_cents": 0, "refund_count": 0})
    r = D.assemble("2026-W50", DAYS, m)
    assert r["gross_paid_cents"] == 40000, "aucune conversion : le dollar n'entre pas dans le total en euros"
    assert r["detail"]["other_currencies"] == [{"currency": "USD", "gross_cents": 99999, "refund_cents": 0, "sales_cents": 0}]
    assert any(a["code"] == "MIXED_CURRENCY" for a in r["detail"]["quality"]["anomalies"])


def test_quality_anomalies_are_reported_with_their_counts():
    m = metrics()
    m["quality"].update(orphan_payments=2, amount_mismatch=1)
    codes = {a["code"]: a["count"] for a in D.assemble("2026-W50", DAYS, m)["detail"]["quality"]["anomalies"]}
    assert codes == {"ORPHAN_PAYMENTS": 2, "AMOUNT_MISMATCH": 1}


def test_the_fingerprint_ignores_run_dependent_data_but_not_a_late_correction():
    base = D.assemble("2026-W50", DAYS, metrics(), previous())
    other_snapshot = metrics()
    other_snapshot["pilotage"]["snapshot"] = {"active_low_stock": 999, "critical_low_stock": 500}
    assert D.assemble("2026-W50", DAYS, other_snapshot, previous(gross=1))["fingerprint"] == base["fingerprint"], \
        "l'état du moment des alertes et la comparaison ne créent pas de fausse révision"
    corrected = metrics()
    corrected["by_provider"][0]["gross_cents"] += 100
    corrected["by_day"][0]["gross_cents"] += 100
    assert D.assemble("2026-W50", DAYS, corrected, previous())["fingerprint"] != base["fingerprint"], "une correction de chiffres produit une autre empreinte"


def test_change_summary_lists_only_what_changed():
    a = D.assemble("2026-W50", DAYS, metrics())
    m = metrics()
    m["by_provider"][0]["gross_cents"] += 700
    b = D.assemble("2026-W50", DAYS, m)
    a["revision"] = 1
    s = D.change_summary(a, b)
    assert s["previous_revision"] == 1
    assert set(s["fields"]) == {"gross_paid_cents", "net_cash_cents"} and s["fields"]["gross_paid_cents"] == {"before": 40000, "after": 40700, "delta": 700}


def test_the_report_states_its_conventions_and_limits():
    r = D.assemble("2026-W50", DAYS, copy.deepcopy(metrics()))
    conv = r["detail"]["conventions"]
    assert "taxe" in conv["tax_and_delivery"] and "SIMULÉS" in conv["money_mode"]
    assert any("catégorie" in x for x in r["detail"]["limits"]) and any("livraison" in x for x in r["detail"]["limits"])


def test_the_report_declares_how_every_payment_was_matched_to_its_order():
    m = metrics()
    m["quality"]["matching"] = {"payments": {"correlation": 7, "date_rule": 2, "none": 1}, "refunds": {"payment_id": 1, "date_rule": 0, "none": 0}}
    q = D.assemble("2026-W50", DAYS, m)["detail"]["quality"]["matching"]
    assert q["payments"] == {"correlation": 7, "date_rule": 2, "none": 1} and q["refunds"]["payment_id"] == 1
    assert "DURABLE" in D.CONVENTIONS["matching"] and "aucun paiement n'est exclu" in D.CONVENTIONS["matching"]
    assert D.assemble("2026-W50", DAYS, metrics())["detail"]["quality"]["matching"]["payments"] == {"correlation": 0, "date_rule": 0, "none": 0}, "valeur par défaut explicite, jamais absente"
    other = metrics()
    other["quality"]["matching"] = {"payments": {"correlation": 1, "date_rule": 8, "none": 1}, "refunds": {"payment_id": 1, "date_rule": 0, "none": 0}}
    assert D.assemble("2026-W50", DAYS, other)["fingerprint"] != D.assemble("2026-W50", DAYS, m)["fingerprint"], "un changement de méthode de rattachement est un changement de rapport"

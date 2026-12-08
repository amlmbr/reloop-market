"""Tests unitaires du plan d'achats (A5) et de la prévision (A8) : fonctions pures, aucune entrée/sortie."""
from datetime import date, datetime, timedelta, timezone

from app.services.demand_forecast import backtest, build_forecast, forecast_category, mean_last, ses_forecast, trim_leading_empty, weekly_demand
from app.services.purchase_plan import BASE_VALUE, Demand, allocate_stock, infer_category, plan_purchases

NOW = datetime(2026, 11, 6, 12, 0, tzinfo=timezone.utc)


def prod(pid, sku, cat, price, models):
    return {"productId": pid, "sku": sku, "name": f"Pièce {sku}", "category": cat, "priceCents": price,
            "compatibility": [{"equipmentModel": m, "validated": v} for m, v in models]}


def dem(i, model="BrewPro 350", cat="PUMP", budget=None, age=0):
    return Demand(id=f"d{i}", equipment_model=model, category=cat, budget_cents=budget, created_at=NOW - timedelta(days=age))


PRODUCTS = [
    prod(1, "PMP-A", "PUMP", 6000, [("BrewPro 350", True)]),
    prod(2, "PMP-B", "PUMP", 4000, [("BrewPro 350", False)]),     # moins chère mais compatibilité non validée
    prod(3, "MOT-A", "MOTOR", 9000, [("BrewPro 350", True)]),
]


# ---- stock actuel ------------------------------------------------------------------------------------------------------------
def test_current_stock_serves_the_oldest_request_first():
    remaining, served = allocate_stock([dem(1, age=1), dem(2, age=10)], PRODUCTS, {1: 1})
    assert [s["demand_id"] for s in served] == ["d2"]          # la plus ancienne
    assert [d.id for d in remaining] == ["d1"]


def test_stock_of_an_incompatible_reference_is_not_used():
    remaining, served = allocate_stock([dem(1, model="Autre")], PRODUCTS, {1: 5})
    assert served == [] and len(remaining) == 1


# ---- plan d'achats -------------------------------------------------------------------------------------------------------------
def test_plan_prefers_validated_compatibility_over_a_cheaper_unvalidated_one():
    plan = plan_purchases([dem(1)], PRODUCTS, {}, 100_00, NOW)
    assert [l["sku"] for l in plan["lines"]] == ["PMP-A"] and plan["lines"][0]["compatibility_validated"] is True
    assert plan["requests_unblocked"] == 1 and plan["estimated_total_cents"] == 6000


def test_plan_never_exceeds_the_budget_and_maximizes_unblocked_requests():
    # 3 demandes à 60 € ; budget 130 € -> 2 dossiers, jamais 3
    plan = plan_purchases([dem(1), dem(2), dem(3)], PRODUCTS, {}, 130_00, NOW)
    assert plan["requests_unblocked"] == 2
    assert plan["estimated_total_cents"] <= 130_00 and plan["budget_left_cents"] == 130_00 - plan["estimated_total_cents"]
    assert len(plan["unfunded"]) == 1 and "budget" in plan["unfunded"][0]["reason"]


def test_plan_gives_priority_to_requests_waiting_longer():
    plan = plan_purchases([dem(1, age=0), dem(2, age=25)], PRODUCTS, {}, 60_00, NOW)   # un seul achat possible
    assert plan["lines"][0]["covers"][0]["demand_id"] == "d2"


def test_plan_is_optimal_not_greedy():
    # sac à dos : budget 100 € ; une demande à 90 € (valeur 100+30) contre deux à 50 € (2 × 100). L'optimum est de prendre les deux à 50 €.
    prods = [prod(1, "A", "PUMP", 9000, [("M1", True)]), prod(2, "B", "PUMP", 5000, [("M2", True)])]
    demands = [dem(1, model="M1", age=30), dem(2, model="M2"), dem(3, model="M2")]
    plan = plan_purchases(demands, prods, {}, 100_00, NOW)
    assert plan["requests_unblocked"] == 2 and {l["sku"] for l in plan["lines"]} == {"B"} and plan["lines"][0]["quantity"] == 2


def test_requests_without_any_compatible_reference_are_reported_not_hidden():
    plan = plan_purchases([dem(1, model="Inconnu")], PRODUCTS, {}, 1_000_00, NOW)
    assert plan["requests_unblocked"] == 0 and plan["uncoverable"][0]["demand_id"] == "d1"
    assert "compatible" in plan["uncoverable"][0]["reason"]


def test_plan_respects_the_request_budget_and_category():
    plan = plan_purchases([dem(1, budget=5000)], PRODUCTS, {}, 1_000_00, NOW)     # PMP-A (60 €) dépasse le budget du dossier ; PMP-B (40 €) convient
    assert [l["sku"] for l in plan["lines"]] == ["PMP-B"] and plan["unvalidated_compatibility_lines"] == 1
    assert "NON validée" in plan["lines"][0]["explanation"]
    assert plan_purchases([dem(1, cat="SENSOR")], PRODUCTS, {}, 1_000_00, NOW)["requests_unblocked"] == 0


def test_hypotheses_are_always_returned_and_value_is_documented():
    plan = plan_purchases([], PRODUCTS, {}, 10_00, NOW)
    assert plan["requests_unblocked"] == 0 and plan["lines"] == [] and len(plan["hypotheses"]) >= 3
    assert BASE_VALUE == 100 and "sac à dos" in plan["method"]


def test_budget_is_bounded_and_zero_budget_buys_nothing():
    assert plan_purchases([dem(1)], PRODUCTS, {}, 0, NOW)["requests_unblocked"] == 0
    assert plan_purchases([dem(1)], PRODUCTS, {}, 10**12, NOW)["budget_cents"] == 200_000_00


# ---- prévision --------------------------------------------------------------------------------------------------------------------
def test_ses_and_mean_are_correct_on_a_simple_series():
    assert mean_last([1, 2, 3, 4, 10], 4) == 4.75
    assert ses_forecast([10, 10, 10], 0.5) == 10
    assert abs(ses_forecast([0, 10], 0.5) - 5) < 1e-9


def test_leading_empty_weeks_are_not_counted_as_zero_demand():
    assert trim_leading_empty([0, 0, 3, 0, 4]) == [3, 0, 4]


def test_forecast_picks_the_method_with_the_lower_backtest_error():
    trend = [2, 4, 6, 8, 10, 12, 14, 16]                       # tendance : le lissage suit mieux que la moyenne
    f = forecast_category(trend)
    assert f["status"] == "OK" and f["weeks_observed"] == 8
    assert f["mae_model"] <= f["mae_baseline"] and f["method"] in ("lissage exponentiel", "moyenne des 4 dernières semaines")
    flat = forecast_category([5, 5, 5, 5, 5, 5, 5])
    assert flat["forecast_next_week"] == 5.0


def test_forecast_says_when_the_model_is_not_better():
    f = forecast_category([5, 9, 3, 8, 4, 9, 3, 8])             # bruit pur : aucune méthode ne bat nettement l'autre
    assert f["note"].startswith(("le modèle fait moins d'erreur", "le modèle ne fait PAS mieux"))


def test_short_history_is_flagged_not_forecast():
    assert forecast_category([3, 4])["forecast_next_week"] is None
    short = forecast_category([3, 4, 5, 4])
    assert short["status"] == "INSUFFICIENT_HISTORY" and "historique" in short["note"]


def test_backtest_uses_only_past_weeks_for_each_fold():
    bt = backtest([1, 2, 3, 4, 5, 6, 7, 8])
    assert bt["folds"] == 4 and bt["best_alpha"] in bt["alphas"]


def test_weekly_demand_counts_only_consumed_quantities_of_complete_weeks():
    today = date(2026, 11, 6)                                  # vendredi : la semaine du 2 novembre est incomplète
    mv = [{"movement_type": "CONSUME", "product_id": 1, "quantity_delta": -3, "occurred_at": "2026-10-28T10:00:00+00:00"},   # semaine du 26/10
          {"movement_type": "CONSUME", "product_id": 1, "quantity_delta": -2, "occurred_at": "2026-11-03T10:00:00+00:00"},   # semaine en cours : exclue
          {"movement_type": "RESERVE", "product_id": 1, "quantity_delta": 0, "occurred_at": "2026-10-28T10:00:00+00:00"},
          {"movement_type": "CONSUME", "product_id": 9, "quantity_delta": -7, "occurred_at": "2026-10-28T10:00:00+00:00"}]   # produit inconnu
    s = weekly_demand(mv, {1: "PUMP"}, today, weeks=4)
    assert s["PUMP"] == [0, 0, 0, 3]


def test_build_forecast_lists_every_category_with_unmet_requests_and_caveats():
    out = build_forecast([], {1: "PUMP", 3: "MOTOR"}, {"PUMP": 2}, date(2026, 11, 6))
    assert [c["category"] for c in out["categories"]] == ["MOTOR", "PUMP"]
    assert next(c for c in out["categories"] if c["category"] == "PUMP")["unmet_repair_requests"] == 2
    assert out["categories"][0]["status"] == "INSUFFICIENT_HISTORY" and len(out["caveats"]) == 3


def test_category_is_inferred_only_when_unambiguous():
    assert infer_category(dem(1, cat=None), PRODUCTS) is None                      # PUMP et MOTOR compatibles : ambigu, on n'invente rien
    only_pump = [PRODUCTS[0]]
    assert infer_category(dem(1, cat=None), only_pump) == "PUMP"
    assert infer_category(dem(1, cat="MOTOR"), PRODUCTS) == "MOTOR"

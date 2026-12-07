"""Plan d'achats multi-pièces branché (A5) : dossiers à plusieurs catégories, stock partagé, parité avec le plan « une pièce », contrat de réponse. Fonctions pures."""
from datetime import datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from app.schemas.repair import RepairCreate
from app.services.recommendations import Demand, plan_purchases, plan_purchases_multipart

NOW = datetime(2026, 11, 6, 12, 0, tzinfo=timezone.utc)


def prod(pid, cat, price, models=("M1",), validated=True):
    return {"productId": pid, "sku": f"S{pid}", "name": f"Pièce {pid}", "category": cat, "priceCents": price, "status": "ACTIVE", "lifecycle": "PUBLISHED",
            "compatibility": [{"equipmentModel": m, "validated": validated} for m in models]}


def dem(i, cat="PUMP", extra=(), budget=None, age=0, model="M1"):
    return Demand(id=f"d{i}", equipment_model=model, category=cat, budget_cents=budget, created_at=NOW - timedelta(days=age), additional_categories=tuple(extra))


PRODUCTS = [prod(1, "PUMP", 5000), prod(2, "MOTOR", 7000), prod(3, "SENSOR", 2000), prod(4, "PUMP", 9000)]


def test_a_two_part_dossier_is_counted_only_when_both_parts_are_funded():
    d = [dem(1, "PUMP", ["MOTOR"])]
    low = plan_purchases_multipart(d, PRODUCTS, {}, 6000, NOW)              # 50 € + 70 € = 120 € > 60 €
    assert low["requests_unblocked"] == 0 and low["lines"] == [] and low["estimated_total_cents"] == 0 and low["unfunded"][0]["demand_id"] == "d1"
    ok = plan_purchases_multipart(d, PRODUCTS, {}, 12000, NOW)
    assert ok["requests_unblocked"] == 1 and ok["estimated_total_cents"] == 12000 and {l["product_id"] for l in ok["lines"]} == {1, 2}
    assert ok["multipart"] is True and ok["dossiers"][0]["status"] == "FUNDED" and len(ok["dossiers"][0]["parts"]) == 2


def test_stock_covering_one_part_reduces_the_purchase_to_the_missing_part():
    r = plan_purchases_multipart([dem(1, "PUMP", ["MOTOR"])], PRODUCTS, {1: 1}, 7000, NOW)
    assert r["estimated_total_cents"] == 7000 and [l["product_id"] for l in r["lines"]] == [2]


def test_fully_stocked_dossier_is_served_without_any_purchase():
    r = plan_purchases_multipart([dem(1, "PUMP", ["MOTOR"])], PRODUCTS, {1: 1, 2: 1}, 0, NOW)
    assert r["requests_unblocked"] == 0 and r["lines"] == [] and r["served_by_current_stock"][0]["demand_id"] == "d1"


def test_shared_stock_is_never_double_counted_between_dossiers():
    ds = [dem(1, "PUMP", ["MOTOR"]), dem(2, "PUMP", ["MOTOR"])]
    r = plan_purchases_multipart(ds, PRODUCTS, {1: 1, 2: 1}, 12000, NOW)    # un seul jeu de pièces en stock pour deux dossiers
    assert r["requests_unblocked"] + len(r["served_by_current_stock"]) == 2
    bought = {l["product_id"]: l["quantity"] for l in r["lines"]}
    assert bought == {1: 1, 2: 1} and r["estimated_total_cents"] == 12000


def test_a_category_without_candidate_makes_the_dossier_uncoverable_with_the_reason():
    r = plan_purchases_multipart([dem(1, "PUMP", ["ELECTRONIC_BOARD"])], PRODUCTS, {}, 99999, NOW)
    assert r["requests_unblocked"] == 0 and "ELECTRONIC_BOARD" in r["uncoverable"][0]["reason"] and r["dossiers"][0]["status"] == "UNCOVERABLE"


def test_the_dossier_budget_applies_to_the_total_of_its_parts():
    r = plan_purchases_multipart([dem(1, "PUMP", ["MOTOR"], budget=10000)], PRODUCTS, {}, 99999, NOW)    # 120 € de pièces > 100 € de budget dossier
    assert r["uncoverable"] and "budget du dossier" in r["uncoverable"][0]["reason"]


def test_most_valuable_combination_wins_over_the_oldest_greedy_choice():
    ds = [dem(1, "PUMP", ["MOTOR"], age=30), dem(2, "SENSOR", age=0), dem(3, "SENSOR", age=0)]
    # budget 70 € : le dossier à 2 pièces (120 €) est hors budget ; les deux dossiers capteur (2 × 20 €) tiennent
    r = plan_purchases_multipart(ds, PRODUCTS, {}, 7000, NOW)
    assert r["requests_unblocked"] == 2 and r["optimal_value"] >= r["baseline_greedy_value"]


def test_single_part_dossiers_give_the_same_outcome_as_the_single_part_planner():
    ds = [dem(i, "PUMP", age=i) for i in range(1, 5)] + [dem(9, "MOTOR", age=2)]
    a = plan_purchases(ds, PRODUCTS, {}, 20000, NOW)
    b = plan_purchases_multipart(ds, PRODUCTS, {}, 20000, NOW)
    assert a["requests_unblocked"] == b["requests_unblocked"] and a["estimated_total_cents"] == b["estimated_total_cents"]


def test_response_keeps_the_fields_used_by_the_draft_and_the_screens():
    r = plan_purchases_multipart([dem(1, "PUMP", ["SENSOR"])], PRODUCTS, {}, 10000, NOW)
    for k in ("budget_cents", "estimated_total_cents", "budget_left_cents", "requests_unblocked", "lines", "unfunded", "uncoverable", "hypotheses", "method"):
        assert k in r
    line = r["lines"][0]
    assert {"product_id", "quantity", "unit_cost_cents", "covers", "compatibility_validated"} <= set(line) and line["covers"][0]["part_category"] in ("PUMP", "SENSOR")
    assert r["budget_left_cents"] == r["budget_cents"] - r["estimated_total_cents"] and len(r["hypotheses"]) >= 3


def test_plan_is_reproducible_and_independent_of_input_order():
    ds = [dem(i, "PUMP", ["MOTOR"] if i % 2 else (), age=i) for i in range(1, 8)]
    assert plan_purchases_multipart(ds, PRODUCTS, {1: 2}, 30000, NOW) == plan_purchases_multipart(list(reversed(ds)), PRODUCTS, {1: 2}, 30000, NOW)


# ---- saisie ----------------------------------------------------------------------------------------------------------------------------------
def test_input_rules_for_additional_categories():
    ok = RepairCreate(equipment_model="M", symptom="x", category="PUMP", additional_categories=["MOTOR", "SENSOR"])
    assert ok.additional_categories == ["MOTOR", "SENSOR"]
    for bad in ({"additional_categories": ["MOTOR"]},                                              # sans catégorie principale
                {"category": "PUMP", "additional_categories": ["PUMP"]},                             # doublon avec la principale
                {"category": "PUMP", "additional_categories": ["MOTOR", "MOTOR"]},
                {"category": "PUMP", "additional_categories": ["MOTOR", "SENSOR", "ACCESSORY", "ELECTRONIC_BOARD"]},   # plus de 3
                {"category": "PUMP", "additional_categories": ["TOASTER"]}):
        with pytest.raises(ValidationError):
            RepairCreate(equipment_model="M", symptom="x", **bad)


def _cov(plan, did):
    d = next(x for x in plan["dossiers"] if x["demand_id"] == did)
    return {p["category"]: (p["coverage"], p["from_stock"], p["to_buy"], p["unit_cost_cents"]) for p in d["parts"]}


def test_each_part_of_a_dossier_says_whether_stock_or_a_purchase_covers_it():
    """Pompe en stock + moteur à acheter : la pompe reste IDENTIFIABLE (coverage STOCK) sans devenir une ligne d'achat ; le moteur est la seule ligne."""
    r = plan_purchases_multipart([dem(1, "PUMP", ["MOTOR"])], PRODUCTS, {1: 1}, 7000, NOW)
    assert _cov(r, "d1") == {"PUMP": ("STOCK", 1, 0, 5000), "MOTOR": ("PURCHASE", 0, 1, 7000)}
    assert [l["product_id"] for l in r["lines"]] == [2] and r["estimated_total_cents"] == 7000
    assert [c["part_category"] for l in r["lines"] for c in l["covers"]] == ["MOTOR"]


def test_without_any_stock_both_parts_are_purchases_and_an_unfunded_dossier_has_no_coverage():
    ok = plan_purchases_multipart([dem(1, "PUMP", ["MOTOR"])], PRODUCTS, {}, 12000, NOW)
    assert _cov(ok, "d1") == {"PUMP": ("PURCHASE", 0, 1, 5000), "MOTOR": ("PURCHASE", 0, 1, 7000)}
    low = plan_purchases_multipart([dem(1, "PUMP", ["MOTOR"])], PRODUCTS, {}, 6000, NOW)
    assert _cov(low, "d1") == {"PUMP": (None, 0, 0, 5000), "MOTOR": (None, 0, 0, 7000)}      # non retenu : rien n'est attribué


def test_a_fully_stocked_dossier_shows_stock_coverage_for_every_part():
    r = plan_purchases_multipart([dem(1, "PUMP", ["MOTOR"])], PRODUCTS, {1: 1, 2: 1}, 0, NOW)
    assert _cov(r, "d1") == {"PUMP": ("STOCK", 1, 0, 5000), "MOTOR": ("STOCK", 1, 0, 7000)} and r["lines"] == []


def test_shared_stock_goes_to_one_dossier_and_the_other_buys():
    ds = [dem(1, "PUMP", ["MOTOR"]), dem(2, "PUMP", ["MOTOR"])]
    r = plan_purchases_multipart(ds, PRODUCTS, {1: 1}, 99999, NOW)     # une seule pompe pour deux dossiers
    from_stock = [(d["demand_id"], p["category"]) for d in r["dossiers"] for p in d["parts"] if p["coverage"] == "STOCK"]
    assert from_stock == [("d1", "PUMP")] or from_stock == [("d2", "PUMP")]
    assert sum(p["from_stock"] for d in r["dossiers"] for p in d["parts"]) == 1

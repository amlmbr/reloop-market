"""Aide à la décision de repairs-service (extensions A5 et A8) sur les services RÉELS : plan d'achats sous budget, prévision de la demande, droits.

Les calculs eux-mêmes (sac à dos, lissage exponentiel, validation glissante) sont testés à part, sans réseau, dans
Backend/innovations/repairs-service/tests/unit/test_purchase_plan_and_forecast.py ; ici on vérifie le branchement : données lues chez les services voisins, droits, passerelle.
"""
import httpx
import pytest

from conftest import GATEWAY, REPAIRS, auth, certified_unit, create_repair, make_product, new_model

PLAN = "/v1/repairs/recommendations/purchases"
FORECAST = "/v1/repairs/recommendations/forecast"


def get(tokens, role, path, base=REPAIRS, **params):
    return httpx.get(f"{base}{path}", params=params, headers=auth(tokens[role]), timeout=90)


@pytest.fixture()
def waiting(tokens):
    """Une demande NON satisfaite : modèle inconnu du stock, pièce compatible au catalogue mais sans aucun exemplaire certifié."""
    model = new_model()
    pid = make_product(tokens, "REC Pompe à acheter", 15000, [(model, True)])
    r = create_repair(tokens, "sales", model, symptom="Pompe hors service")
    assert r.status_code == 201 and r.json()["status"] == "NO_MATCH", r.text
    return {"model": model, "product_id": pid, "repair_id": r.json()["id"]}


def test_plan_proposes_the_missing_reference_within_the_budget(tokens, waiting):
    r = get(tokens, "analyst", PLAN, budget_cents=1_000_000)
    assert r.status_code == 200, r.text
    plan = r.json()
    line = next(l for l in plan["lines"] if l["product_id"] == waiting["product_id"])
    assert line["compatibility_validated"] is True and line["unit_cost_cents"] == 15000 and line["quantity"] >= 1
    assert any(c["demand_id"] == waiting["repair_id"] for c in line["covers"])
    assert plan["estimated_total_cents"] <= plan["budget_cents"] == 1_000_000
    assert plan["budget_left_cents"] == plan["budget_cents"] - plan["estimated_total_cents"]
    assert len(plan["hypotheses"]) >= 3 and "sac à dos" in plan["method"]          # les limites sont toujours annoncées


def test_plan_never_exceeds_a_small_budget_and_says_what_it_left_out(tokens, waiting):
    plan = get(tokens, "admin", PLAN, budget_cents=1000).json()                     # 10 € : la pièce coûte 150 €
    assert plan["lines"] == [] and plan["estimated_total_cents"] == 0
    assert any(u["demand_id"] == waiting["repair_id"] and "budget" in u["reason"] for u in plan["unfunded"])


def test_current_certified_stock_is_used_before_proposing_a_purchase(tokens):
    model = new_model()
    pid = make_product(tokens, "REC Pompe en stock", 9000, [(model, True)])
    certified_unit(tokens, pid, "A")
    r = create_repair(tokens, "sales", model, symptom="Fuite")
    assert r.json()["status"] == "MATCHED"                                           # une pièce certifiée existe déjà
    plan = get(tokens, "admin", PLAN, budget_cents=1_000_000).json()
    assert any(s["demand_id"] == r.json()["id"] for s in plan["served_by_current_stock"])
    assert all(c["demand_id"] != r.json()["id"] for l in plan["lines"] for c in l["covers"])    # aucun achat inutile


def test_forecast_is_honest_about_history_and_compares_with_a_baseline(tokens, waiting):
    r = get(tokens, "logistics", FORECAST, weeks=12)
    assert r.status_code == 200, r.text
    f = r.json()
    assert {c["category"] for c in f["categories"]} >= {"PUMP", "MOTOR", "SENSOR"}
    assert len(f["caveats"]) == 3 and "SORTIES de stock" in f["caveats"][0]
    for c in f["categories"]:
        assert c["status"] in ("OK", "INSUFFICIENT_HISTORY") and c["weeks_observed"] == len(c["history"])
        if c["forecast_next_week"] is not None:
            assert c["forecast_next_week"] >= 0 and c["method"] in ("lissage exponentiel", "moyenne des 4 dernières semaines")
        if "mae_model" in c:                                                         # la comparaison au modèle simple est toujours chiffrée
            assert c["mae_model"] >= 0 and c["mae_baseline"] >= 0 and c["backtest_folds"] >= 1
    pump = next(c for c in f["categories"] if c["category"] == "PUMP")
    assert pump["unmet_repair_requests"] >= 1                                        # la demande non satisfaite est affichée à côté des ventes


@pytest.mark.parametrize("path,params", [(PLAN, {"budget_cents": 100000}), (FORECAST, {})])
def test_rights_staff_only_through_the_gateway_too(tokens, path, params):
    for base in (REPAIRS, GATEWAY):
        assert httpx.get(f"{base}{path}", params=params, timeout=30).status_code == 401
        for role in ("customer", "customer_b", "catalog_manager", "service_account"):
            assert get(tokens, role, path, base, **params).status_code == 403, (base, role)
        for role in ("admin", "sales", "analyst", "logistics"):
            assert get(tokens, role, path, base, **params).status_code == 200, (base, role)


def test_invalid_parameters_are_rejected(tokens):
    assert get(tokens, "admin", PLAN).status_code == 422
    assert get(tokens, "admin", PLAN, budget_cents=-5).status_code == 422
    assert get(tokens, "admin", PLAN, budget_cents=1000, cost_ratio=50).status_code == 422
    assert get(tokens, "admin", FORECAST, weeks=1).status_code == 422

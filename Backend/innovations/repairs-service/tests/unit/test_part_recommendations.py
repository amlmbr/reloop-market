"""Recommandations de pièces (A4, V1) : éligibilité d'abord, score ensuite, raisons calculées, démarrage à froid, diversité, déterminisme. Fonctions pures, sans réseau."""
from datetime import datetime, timezone

import pytest

from app.services.part_recommendations import MODEL_VERSION, Need, best_unit, check_eligibility, diversify, history_need, norm, popularity_signal, recommend

NOW = datetime(2026, 11, 6, 12, 0, tzinfo=timezone.utc)


def prod(pid, cat, price, models, status="ACTIVE", lifecycle="PUBLISHED"):
    return {"productId": pid, "sku": f"SKU-{pid}", "name": f"Pièce {pid}", "category": cat, "priceCents": price, "status": status, "lifecycle": lifecycle,
            "compatibility": [{"equipmentModel": m, "validated": v} for m, v in models]}


def unit(grade="A", status="IN_STOCK", serial="S1", certified="2026-01-01"):
    return {"id": f"u-{serial}", "status": status, "grade": grade, "serial_number": serial, "certified_at": certified}


PRODUCTS = [
    prod(1, "PUMP", 6000, [("BrewPro 350", True)]),
    prod(2, "PUMP", 4000, [("BrewPro 350", False)]),                 # documentée seulement
    prod(3, "MOTOR", 9000, [("BrewPro 350", True), ("Café X", True)]),
    prod(4, "PUMP", 5000, [("Autre Machine", True)]),                # incompatible avec BrewPro
    prod(5, "PUMP", 5500, [("BrewPro 350", True)]),                  # compatible mais SANS stock certifié
    prod(6, "PUMP", 3000, [("BrewPro 350", True)], lifecycle="DRAFT"),   # non publiée
    prod(7, "SENSOR", 2000, [("BrewPro 350", True)], status="ARCHIVED"),
]
STOCK = {1: [unit("A")], 2: [unit("B")], 3: [unit("C")], 4: [unit("A")], 5: [], 6: [unit("A")], 7: [unit("A")]}


def need(model="BrewPro 350", **kw):
    return Need(models={norm(model): 1.0}, explicit=True, **kw)


def ids(res):
    return [i["product_id"] for i in res["items"]]


# ---- éligibilité ---------------------------------------------------------------------------------------------------------------------------
def test_eligibility_is_applied_before_scoring_and_incompatible_parts_are_never_recommended():
    res = recommend("repair", need(), PRODUCTS, STOCK, {}, now=NOW)
    assert set(ids(res)) == {1, 2, 3}                                   # 4 incompatible, 5 sans stock, 6 non publiée, 7 archivée
    assert res["excluded"]["NOT_COMPATIBLE"] == 1 and res["excluded"]["NO_CERTIFIED_STOCK"] == 1 and res["excluded"]["NOT_PUBLISHED_OR_INACTIVE"] == 2


def test_a_high_popularity_never_rescues_an_ineligible_part():
    pop = {4: 1.0, 5: 1.0, 6: 1.0}
    assert not set(ids(recommend("repair", need(), PRODUCTS, STOCK, pop, now=NOW))) & {4, 5, 6}


def test_budget_and_category_are_eliminatory_not_just_scored():
    res = recommend("repair", need(budget_cents=5000), PRODUCTS, STOCK, {}, now=NOW)
    assert set(ids(res)) == {2} and res["excluded"]["OVER_BUDGET"] == 3          # pièces 1, 3 et 5 dépassent 50 €
    res = recommend("repair", need(category="MOTOR"), PRODUCTS, STOCK, {}, now=NOW)
    assert ids(res) == [3]


def test_check_eligibility_lists_every_blocking_reason():
    p = prod(9, "PUMP", 99999, [("Autre", True)], lifecycle="DRAFT")
    assert set(check_eligibility(p, None, need(budget_cents=1000, category="MOTOR"))) == {"NOT_PUBLISHED_OR_INACTIVE", "NOT_COMPATIBLE", "CATEGORY_MISMATCH", "NO_CERTIFIED_STOCK", "OVER_BUDGET"}


def test_violation_rate_is_zero_over_many_random_needs():
    import random
    rnd = random.Random(7)
    models = ["BrewPro 350", "Café X", "Autre Machine", "Inconnu"]
    viol = 0
    for _ in range(200):
        n = need(rnd.choice(models), category=rnd.choice([None, "PUMP", "MOTOR"]), budget_cents=rnd.choice([None, 3000, 6000, 20000]))
        for it in recommend("repair", n, PRODUCTS, STOCK, {1: rnd.random(), 4: 1.0}, now=NOW)["items"]:
            p = next(x for x in PRODUCTS if x["productId"] == it["product_id"])
            ok = (p["status"] == "ACTIVE" and p["lifecycle"] == "PUBLISHED" and STOCK[p["productId"]] and any(norm(c["equipmentModel"]) == list(n.models)[0] for c in p["compatibility"])
                  and (n.category is None or p["category"] == n.category) and (n.budget_cents is None or p["priceCents"] <= n.budget_cents))
            viol += 0 if ok else 1
    assert viol == 0


# ---- classement et raisons -------------------------------------------------------------------------------------------------------------------
def test_validated_compatibility_outranks_documented_even_when_the_documented_part_is_cheaper_or_better_graded():
    res = recommend("repair", need(), PRODUCTS, STOCK, {}, now=NOW)
    assert ids(res)[0] == 1 and ids(res).index(1) < ids(res).index(2)
    by = {i["product_id"]: i for i in res["items"]}
    assert "COMPATIBLE_VALIDATED" in by[1]["reason_codes"] and "COMPATIBLE_DOCUMENTED" in by[2]["reason_codes"]


def test_every_item_carries_the_contract_fields_and_reasons_are_derived_from_codes():
    res = recommend("repair", need(), PRODUCTS, STOCK, {}, now=NOW)
    assert res["model_version"] == MODEL_VERSION and res["generated_at"] == NOW.isoformat() and "probabilité" in res["score_note"]
    for it in res["items"]:
        assert set(("product_id", "score", "reason_codes", "reasons")) <= set(it) and 0 <= it["score"] <= 1 and len(it["reasons"]) == len(it["reason_codes"])


def test_popularity_is_bounded_and_only_breaks_ties_among_eligible_parts():
    pop = popularity_signal({1: 2, 3: 40})
    assert max(pop.values()) == 1.0 and 0 < pop[1] < 1
    base = recommend("repair", need(), PRODUCTS, STOCK, {}, now=NOW)
    popular = recommend("repair", need(), PRODUCTS, STOCK, {3: 1.0}, now=NOW)
    b = {i["product_id"]: i["score"] for i in base["items"]}
    p = {i["product_id"]: i["score"] for i in popular["items"]}
    assert round(p[3] - b[3], 4) <= 0.15 and p[1] == b[1]


def test_ranking_is_deterministic_and_stable_on_ties():
    a = recommend("repair", need(), PRODUCTS, STOCK, {}, now=NOW)
    b = recommend("repair", need(), list(reversed(PRODUCTS)), STOCK, {}, now=NOW)
    assert ids(a) == ids(b)


def test_best_unit_prefers_grade_then_oldest_certification_and_ignores_unavailable_units():
    us = [unit("B", serial="B1"), unit("A", serial="A2", certified="2026-03-01"), unit("A", serial="A1", certified="2026-02-01"), unit("A", status="RESERVED", serial="A0"), unit("Z", serial="Z")]
    assert best_unit(us)["serial_number"] == "A1" and best_unit([unit(status="SOLD")]) is None


# ---- contextes -------------------------------------------------------------------------------------------------------------------------------------
def test_workshop_without_history_or_need_does_not_guess():
    res = recommend("workshop", Need(), PRODUCTS, STOCK, {}, now=NOW)
    assert res["items"] == [] and res["cold_start"] is True and "précisez" in res["message"]


def test_workshop_cold_start_with_an_explicit_category_returns_labelled_eligible_parts_only():
    res = recommend("workshop", Need(category="PUMP", explicit=True), PRODUCTS, STOCK, {}, now=NOW)
    assert set(ids(res)) == {1, 2, 4} and all("EXPLICIT_NEED" in i["reason_codes"] for i in res["items"]) and res["cold_start"] is True


def test_workshop_with_history_weights_recent_models_and_labels_reasons():
    n = history_need([("Café X", 1), ("BrewPro 350", 1), ("BrewPro 350", 1)])
    assert n.models[norm("BrewPro 350")] == 1.0 and 0 < n.models[norm("Café X")] < 1.0       # le modèle le plus fréquent/récent pèse le plus
    res = recommend("workshop", n, PRODUCTS, STOCK, {}, now=NOW)
    assert res["cold_start"] is False and {1, 3} <= set(ids(res)) and all("FROM_HISTORY" in i["reason_codes"] for i in res["items"])


def test_workshop_diversity_caps_one_category_in_the_top_of_the_list():
    products = [prod(i, "PUMP", 1000 + i, [("M", True)]) for i in range(1, 6)] + [prod(10, "MOTOR", 9000, [("M", True)])]
    stock = {p["productId"]: [unit("A")] for p in products}
    res = recommend("workshop", history_need([("M", 1)]), products, stock, {}, limit=4, now=NOW)
    top3 = [i["category"] for i in res["items"][:3]]
    assert top3.count("PUMP") <= 2 and "MOTOR" in top3


def test_similar_excludes_the_reference_and_requires_shared_models_and_same_category():
    ref = PRODUCTS[0]
    res = recommend("similar", Need(), PRODUCTS, STOCK, {}, now=NOW, reference=ref)
    # la pièce 3 (moteur) est écartée par la catégorie ; la pièce 4 ne partage aucun modèle
    assert set(ids(res)) == {2} and "SIMILAR_MODELS" in res["items"][0]["reason_codes"]


def test_unknown_contexts_and_missing_inputs_are_rejected():
    with pytest.raises(ValueError):
        recommend("repair", Need(), PRODUCTS, STOCK, {}, now=NOW)
    with pytest.raises(ValueError):
        recommend("similar", Need(), PRODUCTS, STOCK, {}, now=NOW)


def test_limit_is_clamped():
    assert len(recommend("repair", need(), PRODUCTS, STOCK, {}, limit=1, now=NOW)["items"]) == 1
    assert len(recommend("repair", need(), PRODUCTS, STOCK, {}, limit=10_000, now=NOW)["items"]) <= 20


def test_diversify_keeps_everything_when_not_enough_distinct_categories():
    ranked = [{"category": "PUMP", "product_id": i} for i in range(5)]
    assert [r["product_id"] for r in diversify(ranked, 5)] == [0, 1, 2, 3, 4]

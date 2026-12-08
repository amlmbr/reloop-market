"""Recommandations de pièces (A4, V1) sur les services RÉELS : catalogue GraphQL, inventaire, droits, éligibilité stricte, démarrage à froid.
Les calculs (score, diversité) sont testés sans réseau dans Backend/innovations/repairs-service/tests/unit/test_part_recommendations.py ; ici on vérifie le branchement.
Passe par la passerelle : la route /v1/recommendations y est déclarée."""
import httpx
import pytest

from conftest import GATEWAY, REPAIRS, auth, certified_unit, create_repair, make_product, new_model

URL = "/v1/recommendations"


def get(tokens, role, base=GATEWAY, **params):
    return httpx.get(f"{base}{URL}", params=params, headers=auth(tokens[role]), timeout=90)


def items(r):
    assert r.status_code == 200, r.text
    return {i["product_id"]: i for i in r.json()["items"]}


def test_anonymous_is_401_through_the_gateway():
    assert httpx.get(f"{GATEWAY}{URL}", params={"context": "repair", "equipment_model": "X"}, timeout=30).status_code == 401


def test_only_eligible_parts_are_recommended_for_a_model_and_each_has_reasons_version_and_date(tokens):
    model = new_model()
    good = make_product(tokens, "REC Pompe validée", 8000, [(model, True)])
    doc = make_product(tokens, "REC Pompe documentée", 5000, [(model, False)])
    nostock = make_product(tokens, "REC Pompe sans stock", 4000, [(model, True)])
    other = make_product(tokens, "REC Pompe autre machine", 4000, [(new_model(), True)])
    certified_unit(tokens, good, "A")
    certified_unit(tokens, doc, "B")
    certified_unit(tokens, other, "A")
    r = get(tokens, "customer", context="repair", equipment_model=model)
    got = items(r)
    assert set(got) == {good, doc}                                    # sans stock et incompatible : jamais recommandés
    body = r.json()
    assert body["model_version"].startswith("rules-v") and body["generated_at"] and "probabilité" in body["score_note"]
    assert body["excluded"].get("NO_CERTIFIED_STOCK", 0) >= 1
    assert list(got)[0] == good and "COMPATIBLE_VALIDATED" in got[good]["reason_codes"] and "COMPATIBLE_DOCUMENTED" in got[doc]["reason_codes"]
    assert all(0 <= i["score"] <= 1 and i["reasons"] for i in got.values())


def test_budget_is_eliminatory(tokens):
    model = new_model()
    cheap = make_product(tokens, "REC Pompe économique", 3000, [(model, True)])
    dear = make_product(tokens, "REC Pompe chère", 90000, [(model, True)])
    certified_unit(tokens, cheap, "A")
    certified_unit(tokens, dear, "A")
    assert set(items(get(tokens, "customer", context="repair", equipment_model=model, budget_cents=10000))) == {cheap}


def test_repair_context_uses_the_request_and_respects_ownership(tokens):
    model = new_model()
    pid = make_product(tokens, "REC Pompe dossier", 7000, [(model, True)])
    certified_unit(tokens, pid, "A")
    rid = create_repair(tokens, "customer", model, symptom="Fuite").json()["id"]
    assert pid in items(get(tokens, "customer", context="repair", repair_id=rid))
    assert get(tokens, "customer_b", context="repair", repair_id=rid).status_code == 404         # dossier d'un autre client : même réponse qu'inexistant
    assert pid in items(get(tokens, "sales", context="repair", repair_id=rid))                   # le personnel voit tous les dossiers


def test_workshop_without_history_does_not_guess_and_a_need_unlocks_labelled_results(tokens):
    # customer_b n'a (en principe) aucune demande : démarrage à froid explicite
    r = get(tokens, "customer_b", context="workshop")
    if r.json().get("cold_start") is False:
        pytest.skip("customer_b possède déjà un historique dans cette base")
    assert r.status_code == 200 and r.json()["items"] == [] and "précisez" in r.json()["message"]
    model = new_model()
    pid = make_product(tokens, "REC Pompe besoin", 6000, [(model, True)])
    certified_unit(tokens, pid, "A")
    got = items(get(tokens, "customer_b", context="workshop", equipment_model=model))
    assert pid in got and "EXPLICIT_NEED" in got[pid]["reason_codes"]


def test_workshop_with_history_recommends_parts_for_the_models_already_repaired(tokens):
    model = new_model()
    pid = make_product(tokens, "REC Pompe historique", 6000, [(model, True)])
    certified_unit(tokens, pid, "A")
    assert create_repair(tokens, "customer", model, symptom="Panne").status_code == 201
    r = get(tokens, "customer", context="workshop")
    got = items(r)
    assert r.json()["cold_start"] is False and pid in got and "FROM_HISTORY" in got[pid]["reason_codes"]


def test_similar_parts_share_models_and_category_and_exclude_the_reference(tokens):
    model = new_model()
    a = make_product(tokens, "REC Pompe A", 6000, [(model, True)])
    b = make_product(tokens, "REC Pompe B", 7000, [(model, False)])
    c = make_product(tokens, "REC Pompe C autre", 7000, [(new_model(), True)])
    for p in (a, b, c):
        certified_unit(tokens, p, "A")
    got = items(get(tokens, "customer", context="similar", product_id=a))
    assert b in got and a not in got and c not in got and "SIMILAR_MODELS" in got[b]["reason_codes"]
    assert get(tokens, "customer", context="similar", product_id=999999999).status_code == 404


def test_invalid_inputs_are_422(tokens):
    for params in ({"context": "nope"}, {"context": "similar"}, {"context": "repair"}, {"context": "repair", "equipment_model": "X", "limit": 99}, {"context": "repair", "equipment_model": "X", "category": "TOASTER"}):
        r = get(tokens, "customer", **params)
        assert r.status_code in (409, 422), (params, r.status_code)

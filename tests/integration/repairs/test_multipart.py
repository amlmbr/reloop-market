"""Dossiers multi-pièces (A5) sur les services RÉELS : saisie des pièces complémentaires, contrainte en base, plan d'achats exact (`parts=multi`) via repairs-service et la passerelle.
Les calculs (allocation exacte, stock partagé, offre expirée…) sont testés sans réseau dans Backend/innovations/repairs-service/tests/unit/test_multipart*.py."""
import httpx
import pytest

from conftest import GATEWAY, REPAIRS, auth, certified_unit, create_repair, make_product, new_model, pg_superuser

PLAN = "/v1/repairs/recommendations/purchases"


def plan(tokens, budget, parts="multi", role="admin", base=REPAIRS):
    r = httpx.get(f"{base}{PLAN}", params={"budget_cents": budget, "parts": parts}, headers=auth(tokens[role]), timeout=90)
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture()
def two_part(tokens):
    """Un dossier PUMP + MOTOR dont AUCUNE pièce n'est en stock : pompe 150 €, moteur 200 €, toutes deux à compatibilité validée."""
    model = new_model()
    pump = make_product(tokens, "MP Pompe", 15000, [(model, True)])
    motor = make_product(tokens, "MP Moteur", 20000, [(model, True)], category="MOTOR")
    r = create_repair(tokens, "sales", model, symptom="Pompe et moteur à remplacer", category="PUMP", additional_categories=["MOTOR"])
    assert r.status_code == 201, r.text
    return {"model": model, "pump": pump, "motor": motor, "rid": r.json()["id"], "body": r.json()}


def covered_by(p, rid):
    return {l["product_id"] for l in p["lines"] if any(c["demand_id"] == rid for c in l["covers"])}


def test_additional_parts_are_stored_returned_and_visible_to_the_owner(tokens, two_part):
    assert two_part["body"]["additional_categories"] == ["MOTOR"] and two_part["body"]["category"] == "PUMP"
    mine = httpx.get(f"{REPAIRS}/v1/repairs/{two_part['rid']}", headers=auth(tokens["sales"]), timeout=30).json()
    assert mine["additional_categories"] == ["MOTOR"]


@pytest.mark.parametrize("extra", [
    {"additional_categories": ["MOTOR"]},                                                       # sans catégorie principale
    {"category": "PUMP", "additional_categories": ["PUMP"]},                                      # doublon avec la principale
    {"category": "PUMP", "additional_categories": ["MOTOR", "MOTOR"]},
    {"category": "PUMP", "additional_categories": ["MOTOR", "SENSOR", "ACCESSORY", "ELECTRONIC_BOARD"]},   # plus de trois
    {"category": "PUMP", "additional_categories": ["TOASTER"]},
])
def test_invalid_additional_parts_are_rejected_with_422(tokens, extra):
    assert create_repair(tokens, "sales", new_model(), **extra).status_code == 422


def test_the_database_itself_refuses_inconsistent_additional_parts(tokens):
    """Défense en profondeur : même un INSERT direct (hors API) ne peut pas contourner la règle."""
    import psycopg
    with pg_superuser() as c:
        with pytest.raises(psycopg.errors.CheckViolation):
            c.execute("INSERT INTO repairs.repair_requests (id, created_by, requester_label, equipment_model, symptom, category, additional_categories) "
                      "VALUES (gen_random_uuid(), 'x', 'x', 'M', 's', NULL, ARRAY['MOTOR'])")


def test_multi_plan_funds_a_two_part_dossier_only_when_both_parts_are_affordable(tokens, two_part):
    rid = two_part["rid"]
    full = plan(tokens, 20_000_000)
    assert covered_by(full, rid) == {two_part["pump"], two_part["motor"]}
    assert any(d["demand_id"] == rid and d["status"] == "FUNDED" and len(d["parts"]) == 2 for d in full["dossiers"])
    assert full["multipart"] is True and full["estimated_total_cents"] <= full["budget_cents"]
    # budget d'environ 160 € : la pompe (150 €) tiendrait seule, mais le dossier a besoin des DEUX pièces (350 €) -> jamais financé à moitié
    small = plan(tokens, 16000)
    assert covered_by(small, rid) == set()
    assert any(d["demand_id"] == rid and d["status"] != "FUNDED" for d in small["dossiers"])


def test_single_mode_is_unchanged_and_only_considers_the_main_part(tokens, two_part):
    p = plan(tokens, 20_000_000, parts="single")
    assert covered_by(p, two_part["rid"]) == {two_part["pump"]} and p.get("multipart") in (None, False)


def test_stock_covering_one_part_reduces_the_purchase_to_the_missing_one(tokens, two_part):
    certified_unit(tokens, two_part["pump"], "A")
    # la pompe en stock rend le dossier « MATCHED » : le plan multi doit n'acheter que le moteur manquant
    p = plan(tokens, 20_000_000)
    assert covered_by(p, two_part["rid"]) == {two_part["motor"]}


def test_multi_plan_is_available_through_the_gateway_and_refused_to_customers(tokens, two_part):
    assert covered_by(plan(tokens, 20_000_000, role="analyst", base=GATEWAY), two_part["rid"]) == {two_part["pump"], two_part["motor"]}
    r = httpx.get(f"{GATEWAY}{PLAN}", params={"budget_cents": 1000, "parts": "multi"}, headers=auth(tokens["customer"]), timeout=30)
    assert r.status_code == 403
    assert httpx.get(f"{REPAIRS}{PLAN}", params={"budget_cents": 1000, "parts": "bogus"}, headers=auth(tokens["admin"]), timeout=30).status_code == 422


def test_replaying_the_same_creation_key_does_not_duplicate_a_multi_part_dossier(tokens):
    model = new_model()
    make_product(tokens, "MP Pompe replay", 9000, [(model, True)])
    k = "mp-replay-" + model.replace(" ", "")
    a = create_repair(tokens, "sales", model, key=k, category="PUMP", additional_categories=["SENSOR"])
    b = create_repair(tokens, "sales", model, key=k, category="PUMP", additional_categories=["SENSOR"])
    assert a.status_code == 201 and b.json()["id"] == a.json()["id"]
    assert create_repair(tokens, "sales", model, key=k, category="PUMP", additional_categories=["MOTOR"]).status_code == 409     # même clé, contenu différent


def part_coverage(p, rid):
    d = next(x for x in p["dossiers"] if x["demand_id"] == rid)
    return {x["category"]: (x["coverage"], x["from_stock"], x["to_buy"], x["unit_cost_cents"]) for x in d["parts"]}


def test_each_part_of_a_dossier_states_stock_or_purchase_coverage(tokens, two_part):
    """Plan multi : sans stock, deux achats ; avec la pompe en stock, la pompe reste identifiable (STOCK) mais SEUL le moteur est une ligne d'achat ; dossier non retenu : aucune couverture."""
    rid = two_part["rid"]
    p = plan(tokens, 20_000_000)
    assert part_coverage(p, rid) == {"PUMP": ("PURCHASE", 0, 1, 15000), "MOTOR": ("PURCHASE", 0, 1, 20000)}
    low = plan(tokens, 16000)
    assert part_coverage(low, rid) == {"PUMP": (None, 0, 0, 15000), "MOTOR": (None, 0, 0, 20000)}
    certified_unit(tokens, two_part["pump"], "A")
    p = plan(tokens, 20_000_000)
    assert part_coverage(p, rid) == {"PUMP": ("STOCK", 1, 0, 15000), "MOTOR": ("PURCHASE", 0, 1, 20000)}
    assert covered_by(p, rid) == {two_part["motor"]}                          # la pompe en stock n'est PAS une ligne d'achat
    certified_unit(tokens, two_part["motor"], "A")
    assert part_coverage(plan(tokens, 0), rid) == {"PUMP": ("STOCK", 1, 0, 15000), "MOTOR": ("STOCK", 1, 0, 20000)}

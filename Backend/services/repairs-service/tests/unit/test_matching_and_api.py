"""Tests UNITAIRES : barème et explications de la correspondance (fonction pure), droits par rôle et validation des entrées de l'API
(service simulé). Le comportement contre PostgreSQL, Keycloak, le catalogue et l'inventaire réels est testé dans tests/integration/repairs."""
import time

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from app.services.matching import best_unit, match, normalize
from app.security import TokenValidator

MODEL = "Machine Pro X200"


def product(pid, name, category="PUMP", price=12000, models=((MODEL, True),), status="ACTIVE", lifecycle="PUBLISHED"):
    return {"productId": pid, "sku": f"SKU-{pid}", "name": name, "category": category, "priceCents": price, "status": status, "lifecycle": lifecycle,
            "compatibility": [{"equipmentModel": m, "validated": v, "source": "constructeur" if v else None, "verifiedAt": None} for m, v in models]}


def unit(uid, grade="A", serial=None, certified="2026-10-01T10:00:00Z", wh=1):
    return {"id": uid, "serial_number": serial or f"SN-{uid}", "grade": grade, "status": "IN_STOCK", "warehouse_id": wh, "certified_at": certified}


def test_normalization_ignores_case_and_spacing_only():
    assert normalize("  Machine   Pro  X200 ") == normalize("machine pro x200")
    assert normalize("Machine Pro X200") != normalize("Machine Pro X201")


def test_validated_compatibility_with_grade_a_scores_100_and_explains_every_point():
    props, excluded, considered = match(MODEL, "PUMP", None, [product(1, "Pompe 15 bars")], {1: [unit("u1", "A")]})
    assert considered == 1 and excluded == [] and len(props) == 1
    p = props[0]
    assert p.score == 100 and p.match_type == "EXACT"
    codes = {c["code"]: c["points"] for c in p.explanation["criteria"]}
    assert codes == {"COMPATIBILITE_VALIDEE": 70, "CATEGORIE_RESPECTEE": 10, "QUALITE_GRADE_A": 20}
    assert sum(codes.values()) == p.score and p.explanation["summary"] and p.explanation["warnings"] == []


def test_documented_but_not_validated_is_proposed_lower_with_a_warning():
    props, _, _ = match(MODEL, None, None, [product(1, "Pompe A", models=((MODEL, False),))], {1: [unit("u1", "B")]})
    p = props[0]
    assert p.match_type == "DOCUMENTED" and p.score == 40 + 10 and p.explanation["warnings"]
    assert "CATEGORIE_RESPECTEE" not in {c["code"] for c in p.explanation["criteria"]}  # pas de catégorie demandée : pas de points


def test_ranking_is_by_score_then_price_and_is_deterministic():
    products = [product(1, "Documentée", models=((MODEL, False),)), product(2, "Validée chère", price=30000), product(3, "Validée bon marché", price=10000)]
    units = {1: [unit("a", "A")], 2: [unit("b", "A")], 3: [unit("c", "A")]}
    ranked = [p.product_id for p in match(MODEL, None, None, products, units)[0]]
    assert ranked == [3, 2, 1] and ranked == [p.product_id for p in match(MODEL, None, None, products, units)[0]]


def test_best_unit_prefers_grade_then_oldest_certification_then_serial():
    units = [unit("c", "B", certified="2026-01-01T00:00:00Z"), unit("b", "A", certified="2026-09-01T00:00:00Z"), unit("a", "A", certified="2026-02-01T00:00:00Z")]
    assert best_unit(units)["id"] == "a"
    assert best_unit([{**unit("x"), "status": "RESERVED"}, {**unit("y"), "status": "PENDING_QC"}]) is None


def test_excluded_candidates_carry_their_reasons_and_unrelated_products_are_not_reported():
    products = [product(1, "Sans exemplaire"), product(2, "Mauvaise catégorie", category="MOTOR"), product(3, "Trop chère", price=90000),
                product(4, "Autre machine", models=(("Autre", True),)), product(5, "Brouillon", lifecycle="DRAFT")]
    units = {1: [], 2: [unit("u2")], 3: [unit("u3")]}
    props, excluded, considered = match(MODEL, "PUMP", 50000, products, units)
    assert props == [] and considered == 4  # le brouillon n'est pas examiné
    reasons = {e.product_id: " ".join(e.reasons) for e in excluded}
    assert set(reasons) == {1, 2, 3}  # « Autre machine » n'est pas un candidat : aucun bruit
    assert "aucun exemplaire" in reasons[1] and "catégorie" in reasons[2] and "budget" in reasons[3]


def test_a_non_certified_unit_is_never_proposed():
    props, excluded, _ = match(MODEL, None, None, [product(1, "P")], {1: [{**unit("u"), "status": "PENDING_QC"}]})
    assert props == [] and excluded and "exemplaire" in excluded[0].reasons[0]


def test_at_most_five_proposals():
    products = [product(i, f"P{i}", price=1000 + i) for i in range(1, 9)]
    assert len(match(MODEL, None, None, products, {i: [unit(f"u{i}")] for i in range(1, 9)})[0]) == 5


# ---------------------------------------------------------------------------------------------------------------
ISS, AUD = "http://localhost:18080/realms/reloop", "reloop-api"
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)


def token(roles, sub="u1"):
    now = int(time.time())
    return jwt.encode({"iss": ISS, "aud": AUD, "sub": sub, "exp": now + 300, "typ": "Bearer", "roles": roles, "preferred_username": "tester"}, KEY, algorithm="RS256", headers={"kid": "k"})


class FakeService:
    pool = None

    def __init__(self):
        self.calls = []

    def equipment_models(self):
        return [{"model": MODEL, "products": 1, "validated": 1}]

    def list(self, v, status, page, page_size, urgency=None, overdue=False, sort=None):
        self.calls.append(("list", v.sub, v.is_staff))
        return {"items": [], "total": 0, "page": page, "page_size": page_size}

    def create(self, v, body, idem, cid):
        self.calls.append(("create", v.sub, idem))
        return 201, {"id": "x", "status": "SUBMITTED", **body}

    def detail(self, rid, v):
        return {"id": str(rid)}

    def complete(self, rid, v, installed_on, cid):
        if not (v.roles & {"admin", "logistics"}):
            raise PermissionError()
        return {"id": str(rid), "status": "COMPLETED"}


class FakeRecommendations:
    def __init__(self, calls):
        self.calls = calls

    def purchase_plan(self, v, budget_cents, cost_ratio, multipart=False):
        self.calls.append(("purchase_plan", v.sub, budget_cents, cost_ratio))
        self.last_multipart = multipart
        if not v.is_staff:
            raise PermissionError()
        return {"budget_cents": budget_cents, "lines": []}

    def forecast(self, v, weeks):
        self.calls.append(("forecast", v.sub, weeks))
        return {"weeks_window": weeks, "categories": []}


@pytest.fixture()
def client():
    fake = FakeService()
    fake_recommendations = FakeRecommendations(fake.calls)
    validator = TokenValidator(ISS, AUD, ["RS256"], leeway=0, key_resolver=lambda t: KEY.public_key())
    with TestClient(create_app(Settings(), validator, fake, fake_recommendations)) as c:
        c.fake, c.fake_recommendations = fake, fake_recommendations
        yield c


def hdr(roles, **kw):
    return {"Authorization": f"Bearer {token(roles, **kw)}", **kw.get("extra", {})}


def test_anonymous_gets_401_and_catalog_manager_gets_403(client):
    assert client.get("/v1/repairs").status_code == 401
    r = client.get("/v1/repairs", headers=hdr(["catalog_manager"]))
    assert r.status_code == 403 and r.json()["code"] == "FORBIDDEN"
    assert client.get("/v1/repairs", headers=hdr(["customer"])).status_code == 200


def test_create_requires_an_idempotency_key_and_a_valid_body(client):
    body = {"equipment_model": MODEL, "symptom": "fuite"}
    assert client.post("/v1/repairs", json=body, headers=hdr(["customer"])).status_code == 422
    ok = client.post("/v1/repairs", json=body, headers={**hdr(["customer"]), "Idempotency-Key": "key-12345678"})
    assert ok.status_code == 201 and ok.json()["status"] == "SUBMITTED"
    for bad in ({"equipment_model": "", "symptom": "x"}, {"equipment_model": MODEL, "symptom": ""}, {"equipment_model": MODEL, "symptom": "x", "category": "ROCKET"},
                {"equipment_model": MODEL, "symptom": "x", "budget_cents": -5}):
        r = client.post("/v1/repairs", json=bad, headers={**hdr(["customer"]), "Idempotency-Key": "key-12345678"})
        assert r.status_code == 422 and r.json()["code"] == "VALIDATION_ERROR", bad


def test_the_owner_identity_comes_from_the_token_not_from_the_body(client):
    body = {"equipment_model": MODEL, "symptom": "x", "created_by": "someone-else", "customer_id": 99}
    client.post("/v1/repairs", json=body, headers={**hdr(["customer"], sub="real-sub"), "Idempotency-Key": "key-abcdefgh"})
    assert client.fake.calls[-1][:2] == ("create", "real-sub")


def test_only_admin_and_logistics_can_complete(client):
    rid = "11111111-1111-1111-1111-111111111111"
    for role in ("customer", "sales", "analyst"):
        assert client.post(f"/v1/repairs/{rid}/complete", headers=hdr([role])).status_code == 403, role
    for role in ("admin", "logistics"):
        assert client.post(f"/v1/repairs/{rid}/complete", headers=hdr([role])).status_code == 200, role


def test_malformed_ids_and_status_filter_are_rejected(client):
    assert client.get("/v1/repairs/not-a-uuid", headers=hdr(["admin"])).status_code == 422
    assert client.get("/v1/repairs", params={"status": "NOPE"}, headers=hdr(["admin"])).status_code == 422
    assert client.get("/v1/repairs/equipment-models", headers=hdr(["customer"])).status_code == 200


def test_health_and_metrics_are_open_and_the_correlation_id_is_echoed(client):
    assert client.get("/health/live").json() == {"status": "UP"}
    r = client.get("/v1/repairs", headers={"X-Correlation-Id": "abc-1"})
    assert r.headers["x-correlation-id"] == "abc-1" and r.json()["correlation_id"] == "abc-1"
    assert "repairs_http_requests_total" in client.get("/metrics").text


def test_recommendations_are_staff_only_and_not_mistaken_for_a_repair_id(client):
    for path, params in (("/v1/repairs/recommendations/purchases", {"budget_cents": 100000}), ("/v1/repairs/recommendations/forecast", {})):
        assert client.get(path, params=params).status_code == 401
        for role in ("customer", "catalog_manager", "service_account"):
            assert client.get(path, params=params, headers=hdr([role])).status_code == 403, (path, role)
        for role in ("admin", "sales", "analyst", "logistics"):
            assert client.get(path, params=params, headers=hdr([role])).status_code == 200, (path, role)


def test_recommendation_parameters_are_validated(client):
    h = hdr(["admin"])
    assert client.get("/v1/repairs/recommendations/purchases", headers=h).status_code == 422                              # budget obligatoire
    assert client.get("/v1/repairs/recommendations/purchases", params={"budget_cents": -1}, headers=h).status_code == 422
    assert client.get("/v1/repairs/recommendations/purchases", params={"budget_cents": 1000, "cost_ratio": 9}, headers=h).status_code == 422
    assert client.get("/v1/repairs/recommendations/forecast", params={"weeks": 2}, headers=h).status_code == 422
    ok = client.get("/v1/repairs/recommendations/purchases", params={"budget_cents": 5000, "cost_ratio": 0.5}, headers=h)
    assert ok.status_code == 200 and client.fake.calls[-1][0] == "purchase_plan" and client.fake.calls[-1][2:] == (5000, 0.5) and client.fake_recommendations.last_multipart is False
    multi = client.get("/v1/repairs/recommendations/purchases", params={"budget_cents": 5000, "parts": "multi"}, headers=h)
    assert multi.status_code == 200 and client.fake_recommendations.last_multipart is True
    assert client.get("/v1/repairs/recommendations/purchases", params={"budget_cents": 5000, "parts": "all"}, headers=h).status_code == 422


# ---- besoins par catégorie, quantité (ADR-032) ------------------------------------------------------------------------------------------------
from app.services.matching import match_needs  # noqa: E402
from app.services.repair_service import needs_of  # noqa: E402


def _prod(pid, cat, price=1000):
    return {"productId": pid, "sku": f"SKU{pid}", "name": f"Pièce {pid}", "category": cat, "priceCents": price, "status": "ACTIVE", "lifecycle": "PUBLISHED",
            "compatibility": [{"equipmentModel": "Machine X", "validated": True, "source": "fiche"}]}


def _units(pid, n, grade="A"):
    return [{"id": f"{pid}-{i}", "serial_number": f"S{pid}{i}", "status": "IN_STOCK", "grade": grade, "warehouse_id": 1, "certified_at": f"2026-01-0{i + 1}"} for i in range(n)]


def test_needs_are_the_main_category_then_the_additional_ones():
    assert needs_of({"category": "PUMP", "additional_categories": ["MOTOR", "SENSOR"]}) == ["PUMP", "MOTOR", "SENSOR"]
    assert needs_of({"category": None, "additional_categories": []}) == [None]


def test_every_need_gets_its_own_proposals_and_none_is_forgotten():
    products = [_prod(1, "PUMP"), _prod(2, "MOTOR"), _prod(3, "SENSOR")]
    units = {1: _units(1, 1), 2: _units(2, 1)}                                     # aucun exemplaire de capteur
    proposals, excluded, _ = match_needs("Machine X", ["PUMP", "MOTOR", "SENSOR"], None, products, units)
    assert [(p.need_category, p.product_id) for p in proposals] == [("PUMP", 1), ("MOTOR", 2)]
    assert any(e.need_category == "SENSOR" and "aucun exemplaire" in e.reasons[0] for e in excluded), "le besoin sans exemplaire est expliqué, pas oublié"


def test_a_quantity_needs_that_many_certified_units_and_reserves_them_all():
    products = [_prod(1, "PUMP")]
    ok, _, _ = match_needs("Machine X", ["PUMP"], None, products, {1: _units(1, 3)}, quantity=3)
    assert len(ok) == 1 and ok[0].unit_ids == ["1-0", "1-1", "1-2"] and ok[0].explanation["quantity"] == 3
    short, excluded, _ = match_needs("Machine X", ["PUMP"], None, products, {1: _units(1, 2)}, quantity=3)
    assert short == [] and "2 exemplaire(s)" in excluded[0].reasons[0] and "3" in excluded[0].reasons[0]


def test_the_best_units_are_chosen_first_grade_then_certification_date():
    units = _units(1, 2, "B") + [{"id": "1-A", "serial_number": "SA", "status": "IN_STOCK", "grade": "A", "warehouse_id": 1, "certified_at": "2026-05-01"}]
    ok, _, _ = match_needs("Machine X", ["PUMP"], None, [_prod(1, "PUMP")], {1: units}, quantity=2)
    assert ok[0].unit_ids[0] == "1-A", "le grade A d'abord"


def test_the_watcher_actor_exists_so_the_automatic_matching_can_run():
    """Régression : une réécriture avait supprimé l'acteur technique et la correspondance automatique échouait en silence à chaque tour."""
    from app.services.repair_service import RepairService
    assert RepairService.SYSTEM.username == "système" and "admin" in RepairService.SYSTEM.roles

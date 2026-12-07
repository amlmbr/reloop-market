"""A5 -> A9 -> A6 : le brouillon d'achat et l'assistant reprennent le plan MULTI-PIÈCES (dossier avec pièce principale + moteur complémentaire).
Cas de référence : dossier PUMP + MOTOR ; (a) aucune pièce en stock : deux achats ; (b) pompe en stock : le moteur est le SEUL achat, la pompe reste identifiable sans devenir une ligne.
Passerelle et dépôt simulés (aucun réseau) : ces tests prouvent la construction du contenu, des outils et des garde-fous, pas la pile réelle (voir tests/integration/assistant)."""
import asyncio

import pytest

from app.services import proposals as P
from app.core.config import Settings
from app.services.tools import build_registry, execute
from conftest import FakeGateway, MemoryRepo
from test_tools_agent import CORPUS, ctx

REGISTRY = build_registry()
RID = "3f2a9c1d-0000-4000-8000-0000000000aa"
OTHER = "9b1c0d2e-0000-4000-8000-0000000000bb"


def run(c):
    return asyncio.run(c)


def line(pid, sku, qty, unit, covers, cat="PUMP"):
    return {"product_id": pid, "sku": sku, "name": f"Pièce {sku}", "category": cat, "unit_cost_cents": unit, "quantity": qty, "total_cents": qty * unit, "compatibility_validated": True,
            "covers": [{"demand_id": d, "equipment_model": "M1", "waiting_days": 0, "label": "x", "part_category": pc} for d, pc in covers], "explanation": "x"}


def part(cat, pid, sku, coverage, unit, to_buy):
    return {"category": cat, "product_id": pid, "sku": sku, "compatibility_validated": True, "unit_cost_cents": unit, "coverage": coverage, "from_stock": 1 - to_buy if coverage else 0, "to_buy": to_buy}


def multi_plan(pump_in_stock: bool):
    pump = part("PUMP", 1, "S1", "STOCK" if pump_in_stock else "PURCHASE", 15000, 0 if pump_in_stock else 1)
    motor = part("MOTOR", 2, "S2", "PURCHASE", 20000, 1)
    lines = ([] if pump_in_stock else [line(1, "S1", 1, 15000, [(RID, "PUMP")])]) + [line(2, "S2", 1, 20000, [(RID, "MOTOR")], "MOTOR")]
    total = sum(l["total_cents"] for l in lines)
    return {"budget_cents": 5_000_000, "estimated_total_cents": total, "budget_left_cents": 5_000_000 - total, "requests_considered": 1, "served_by_current_stock": [], "requests_unblocked": 1, "lines": lines,
            "unfunded": [], "uncoverable": [], "unvalidated_compatibility_lines": 0, "method": "m", "hypotheses": ["h1", "h2", "h3"], "multipart": True,
            "dossiers": [{"demand_id": RID, "equipment_model": "M1", "parts": [pump, motor], "status": "FUNDED"}]}


def single_plan():
    """Ce que renvoie le mode single pour ce dossier : la pompe seule, jamais le moteur ; pas de clé `dossiers` ni `multipart` (forme historique)."""
    base = {k: v for k, v in multi_plan(False).items() if k not in ("dossiers", "multipart")}
    return {**base, "lines": [line(1, "S1", 1, 15000, [(RID, None)])], "estimated_total_cents": 15000}


def gateway(plan_multi, plan_single=None, repair=None):
    def plans(params):
        return plan_multi if params.get("parts") == "multi" else (plan_single or single_plan())
    repair = repair or {"id": RID, "status": "MATCHED", "equipment_model": "M1", "category": "PUMP", "additional_categories": ["MOTOR"], "symptom": "s", "budget_cents": 80000, "created_at": "2026-11-06T10:00:00Z",
                        "proposals": [{"rank": 1, "product_name": "Pompe", "grade": "A", "score": 100, "match_type": "EXACT", "status": "PROPOSED", "price_cents": 15000}], "excluded": []}
    g = FakeGateway({"/v1/repairs/recommendations/purchases": plans, f"/v1/repairs/{RID}": repair, "/v1/repairs": {"items": [{"id": RID}]}})
    return g


# ---- contenu du brouillon -------------------------------------------------------------------------------------------------------------
def test_the_draft_keeps_the_motor_line_with_dossier_reference_quantity_and_cost():
    c = P.canonical_multi(5_000_000, multi_plan(False))
    assert [(l["sku"], l["quantity"], l["unit_cost_cents"], l["demands"]) for l in c["lines"]] == [("S1", 1, 15000, [RID]), ("S2", 1, 20000, [RID])]
    assert [(x["demand_id"], x["part_category"]) for l in c["lines"] for x in l["covers"]] == [(RID, "PUMP"), (RID, "MOTOR")]
    assert c["total_cents"] == 35000 and c["parts_mode"] == "multi" and c["already_covered"] == []


def test_a_part_already_in_stock_is_identifiable_but_never_a_purchase_line():
    c = P.canonical_multi(5_000_000, multi_plan(True))
    assert [l["sku"] for l in c["lines"]] == ["S2"] and c["total_cents"] == 20000                 # seul le moteur est acheté
    cov = c["coverage"][0]
    assert {p["category"]: p["coverage"] for p in cov["parts"]} == {"PUMP": "STOCK", "MOTOR": "PURCHASE"}
    assert cov["parts"][0]["quantity_to_buy"] == 0 and cov["demand_id"] == RID


def test_a_fully_stocked_dossier_is_listed_as_already_covered_without_any_line():
    plan = multi_plan(True)
    plan["dossiers"][0]["parts"][1] = part("MOTOR", 2, "S2", "STOCK", 20000, 0)
    plan["lines"], plan["estimated_total_cents"] = [], 0
    c = P.canonical_multi(5_000_000, plan)
    assert c["lines"] == [] and c["coverage"] == [] and [x["demand_id"] for x in c["already_covered"]] == [RID] and c["total_cents"] == 0


def test_unfunded_dossiers_are_not_in_the_draft():
    plan = multi_plan(False)
    plan["dossiers"][0]["status"] = "UNFUNDED"
    plan["lines"], plan["estimated_total_cents"] = [], 0
    c = P.canonical_multi(5_000_000, plan)
    assert c["lines"] == [] and c["coverage"] == [] and c["already_covered"] == []


def test_single_content_is_unchanged_byte_for_byte_by_the_multi_work():
    """Compatibilité du mode single : `canonical` ne produit aucune clé nouvelle (même contenu, même empreinte qu'avant)."""
    c = P.canonical(5_000_000, single_plan()["lines"])
    assert set(c) == {"supplier", "currency", "budget_cents", "total_cents", "lines"} and set(c["lines"][0]) == {"product_id", "sku", "quantity", "unit_cost_cents", "demands"}
    assert P.incomplete_dossiers(c) == []


def test_the_hash_covers_the_coverage_so_any_change_invalidates_an_approval():
    a = P.content_hash(P.canonical_multi(5_000_000, multi_plan(False)))
    assert a == P.content_hash(P.canonical_multi(5_000_000, multi_plan(False)))                 # déterministe
    assert a != P.content_hash(P.canonical_multi(5_000_000, multi_plan(True)))


def test_removing_a_purchase_line_marks_the_dossier_incomplete_and_blocks_submission():
    c = P.canonical_multi(5_000_000, multi_plan(False))
    cut = P.remove_lines(c, {2})
    assert [l["sku"] for l in cut["lines"]] == ["S1"] and cut["total_cents"] == 15000
    assert cut["coverage"][0]["status"] == "INCOMPLETE" and cut["coverage"][0]["missing"] == ["MOTOR"] and P.incomplete_dossiers(cut) == [RID]
    assert P.incomplete_dossiers(c) == [] and P.content_hash(cut) != P.content_hash(c)
    assert P.remove_lines({"lines": [{"product_id": 1, "quantity": 1, "unit_cost_cents": 5, "demands": []}], "total_cents": 5}, {1})["lines"] == []   # single : inchangé


# ---- outils de l'assistant --------------------------------------------------------------------------------------------------------------------
def test_get_repair_exposes_the_main_part_and_the_complementary_categories():
    status, out, _ = run(execute(ctx({"admin"}, gateway(multi_plan(False))), REGISTRY["get_repair"], {"repair": RID[:8]}))
    assert status == "ok" and out.data["main_part_category"] == "PUMP" and out.data["additional_categories"] == ["MOTOR"]
    assert "MOTOR" in out.data["parts_scope"] and "get_repair_procurement" in out.data["parts_scope"] and "MOTOR" in out.summary


def test_get_repair_for_a_simple_dossier_says_there_is_no_complementary_part():
    simple = {"id": RID, "status": "MATCHED", "equipment_model": "M1", "category": "PUMP", "additional_categories": [], "created_at": "2026-11-06T10:00:00Z", "proposals": [], "excluded": []}
    status, out, _ = run(execute(ctx({"admin"}, gateway(multi_plan(False), repair=simple)), REGISTRY["get_repair"], {"repair": RID[:8]}))
    assert out.data["additional_categories"] == [] and "aucune pièce complémentaire" in out.data["parts_scope"]


def test_the_purchase_plan_tool_uses_the_multi_calculation_by_default_and_separates_stock_from_purchases():
    gw = gateway(multi_plan(True))
    status, out, _ = run(execute(ctx({"sales"}, gw), REGISTRY["get_purchase_plan"], {"budget_eur": 50000}))
    assert gw.calls[-1]["params"]["parts"] == "multi" and out.data["mode"] == "multi"
    assert [l["sku"] for l in out.data["lines"]] == ["S2"] and out.data["lines"][0]["dossiers"] == [{"ref": RID[:8], "part": "MOTOR"}]
    assert out.data["already_covered_by_stock"] == [{"dossier": RID[:8], "model": "M1", "parts_from_stock": [{"category": "PUMP", "sku": "S1"}], "all_parts_from_stock": False}]
    status, out, _ = run(execute(ctx({"sales"}, gw), REGISTRY["get_purchase_plan"], {"budget_eur": 50000, "parts": "single"}))
    assert gw.calls[-1]["params"]["parts"] == "single" and out.data["mode"] == "single"                          # le mode single reste disponible


def test_prepare_proposal_defaults_to_multi_and_keeps_the_motor():
    repo, gw = MemoryRepo(), gateway(multi_plan(False))
    status, out, _ = run(execute(ctx({"sales"}, gw, repo), REGISTRY["prepare_purchase_proposal"], {"budget_eur": 50000}))
    assert status == "ok" and out.data["mode"] == "multi" and out.data["lines"] == 2 and out.data["status"] == "DRAFT"
    stored = next(iter(repo.proposals.values()))["content"]
    assert {l["sku"] for l in stored["lines"]} == {"S1", "S2"} and stored["parts_mode"] == "multi"
    assert [p["sku"] for p in out.data["purchases"]] == ["S1", "S2"]


def test_prepare_proposal_single_keeps_the_historical_content():
    repo, gw = MemoryRepo(), gateway(multi_plan(False))
    status, out, _ = run(execute(ctx({"sales"}, gw, repo), REGISTRY["prepare_purchase_proposal"], {"budget_eur": 50000, "parts": "single"}))
    stored = next(iter(repo.proposals.values()))["content"]
    assert out.data["mode"] == "single" and [l["sku"] for l in stored["lines"]] == ["S1"] and "parts_mode" not in stored


def test_multi_and_single_drafts_have_distinct_idempotency_keys_and_a_replay_creates_nothing():
    repo, gw = MemoryRepo(), gateway(multi_plan(False))
    c = ctx({"sales"}, gw, repo)
    a = run(execute(c, REGISTRY["prepare_purchase_proposal"], {"budget_eur": 50000}))[1].data
    b = run(execute(c, REGISTRY["prepare_purchase_proposal"], {"budget_eur": 50000}))[1].data
    s = run(execute(c, REGISTRY["prepare_purchase_proposal"], {"budget_eur": 50000, "parts": "single"}))[1].data
    assert a["proposal_id"] == b["proposal_id"] and b["already_existed"] and s["proposal_id"] != a["proposal_id"] and len(repo.proposals) == 2


def test_procurement_of_one_dossier_distinguishes_covered_parts_purchases_and_the_draft_status():
    repo, gw = MemoryRepo(), gateway(multi_plan(True))
    c = ctx({"sales"}, gw, repo)
    run(execute(c, REGISTRY["prepare_purchase_proposal"], {"budget_eur": 50000}))
    status, out, _ = run(execute(c, REGISTRY["get_repair_procurement"], {"repair": RID[:8]}))
    d = out.data
    assert status == "ok" and d["plan_status"] == "FUNDED" and d["main_part_category"] == "PUMP" and d["additional_categories"] == ["MOTOR"]
    assert [(p["role"], p["category"], p["coverage"]) for p in d["parts"]] == [("principale", "PUMP", "STOCK"), ("complémentaire", "MOTOR", "PURCHASE")]
    assert [p["category"] for p in d["already_covered_by_stock"]] == ["PUMP"]
    assert [(x["sku"], x["part"]) for x in d["purchases_proposed"]] == [("S2", "MOTOR")]
    assert [(x["status"], x["mode"], x["lines_for_dossier"], x["incomplete"]) for x in d["drafts"]] == [("DRAFT", "multi", [{"sku": "S2", "quantity": 1}], False)]
    assert "n'est PAS une commande" in d["reading"]


def test_procurement_reports_a_dossier_the_plan_cannot_cover_and_a_missing_draft():
    plan = multi_plan(False)
    plan["dossiers"][0]["status"], plan["lines"] = "UNCOVERABLE", []
    plan["uncoverable"] = [{"demand_id": RID, "equipment_model": "M1", "reason": "aucune référence « MOTOR » compatible avec ce modèle"}]
    status, out, _ = run(execute(ctx({"analyst"}, gateway(plan), MemoryRepo()), REGISTRY["get_repair_procurement"], {"repair": RID[:8]}))
    assert out.data["plan_status"] == "UNCOVERABLE" and "MOTOR" in out.data["uncoverable_reason"] and out.data["drafts"] == [] and out.data["purchases_proposed"] == []


def test_procurement_tool_follows_roles_and_the_users_own_access():
    assert "get_repair_procurement" in {t.name for t in REGISTRY.values() if t.allowed({"analyst"})}
    assert "get_repair_procurement" not in {t.name for t in REGISTRY.values() if t.allowed({"catalog_manager"})}


def test_procurement_output_carries_the_basic_facts_so_a_wrong_tool_choice_still_answers_well():
    repo = MemoryRepo()
    status, out, _ = run(execute(ctx({"sales"}, gateway(multi_plan(True)), repo), REGISTRY["get_repair_procurement"], {"repair": RID[:8]}))
    assert out.data["equipment_model"] == "M1" and out.data["status"] == "MATCHED" and out.data["best_proposal"]["product"] == "Pompe"


def test_the_two_dossier_tools_have_distinct_purposes_in_their_descriptions():
    assert "UNIQUEMENT" in REGISTRY["get_repair_procurement"].description and "get_repair" in REGISTRY["get_repair_procurement"].description
    assert "statut" in REGISTRY["get_repair"].description and "complémentaires" in REGISTRY["get_repair"].description

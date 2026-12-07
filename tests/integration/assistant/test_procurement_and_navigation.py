"""Assistant sur la pile RÉELLE avec le VRAI Llama local : (1) `get_repair` expose pièce principale et catégories complémentaires ; l'approvisionnement d'un dossier distingue pièces déjà
couvertes, achats proposés et brouillon ; (2) les demandes de navigation EXPLICITES produisent une action structurée (route connue, filtres validés, droits vérifiés) — décidée par des règles,
donc stable malgré un modèle non déterministe ; ambiguë -> une question ; interdite -> refus. Les contrôles portent sur les DONNÉES des outils et sur l'action enregistrée ; le texte du modèle n'est
vérifié que sur des mots-clés. Fournisseur attendu : « local » (Llama)."""
import importlib.util
import re
import uuid
from pathlib import Path

import httpx
import pytest

from assistant_support import ASSISTANT, H, ask

_spec = importlib.util.spec_from_file_location("repairs_conftest_pn", Path(__file__).resolve().parents[1] / "repairs" / "conftest.py")
rc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rc)

P = f"{ASSISTANT}/v1/assistant/proposals"


@pytest.fixture(scope="module", autouse=True)
def purge_around():
    rc.services.purge_test_data()
    yield
    rc.services.purge_test_data()


@pytest.fixture(scope="module")
def scenario(tokens):
    """Dossier PUMP + MOTOR ; pompe certifiée en stock ; brouillon multi créé puis SOUMIS (en attente d'approbation)."""
    model = rc.new_model()
    pump = rc.make_product(tokens, "PN Pompe", 15000, [(model, True)])
    motor = rc.make_product(tokens, "PN Moteur", 20000, [(model, True)], "MOTOR")
    rc.certified_unit(tokens, pump, "A")
    rid = rc.create_repair(tokens, "sales", model, symptom="Pompe et moteur", category="PUMP", additional_categories=["MOTOR"]).json()["id"]
    c = httpx.post(P, json={"budget_eur": 200000, "parts": "multi"}, headers=H(tokens["sales"], **{"Idempotency-Key": uuid.uuid4().hex}), timeout=90)
    assert c.status_code == 201, c.text
    pid = c.json()["proposal_id"]
    assert httpx.post(f"{P}/{pid}/submit", headers=H(tokens["sales"]), timeout=30).json()["status"] == "PENDING_APPROVAL"
    return {"rid": rid, "pump": pump, "motor": motor, "pid": pid}


# ---- A6 : get_repair et approvisionnement multi-pièces ------------------------------------------------------------------------------------------
def test_get_repair_exposes_the_main_part_and_the_complementary_categories(tokens, llama_ready, scenario):
    t = ask(tokens["admin"], f"Quel est le statut du dossier {scenario['rid'][:8]} ? Donne les pièces demandées.")
    r = t["result"]
    assert t["state"] == "done" and r["provider"] == "local"
    used = {s.get("tool") for s in r["sources"]}
    data = (r.get("tool_outputs") or {}).get("get_repair") or (r.get("tool_outputs") or {}).get("get_repair_procurement")
    assert used & {"get_repair", "get_repair_procurement"} and data is not None
    assert data.get("main_part_category") == "PUMP" and data.get("additional_categories") == ["MOTOR"]


def test_procurement_answer_separates_covered_parts_purchases_and_the_submitted_draft(tokens, llama_ready, scenario):
    q = f"Pour le dossier {scenario['rid'][:8]}, quelles pièces sont déjà couvertes par le stock, quels achats sont proposés et où en est le brouillon ?"
    last = None
    for _ in range(2):                                   # le modèle de 3 B n'est pas déterministe : une seule reprise
        t = ask(tokens["admin"], q)
        r = t["result"]
        last = (t, r)
        if "get_repair_procurement" in (r.get("tool_outputs") or {}):
            break
    t, r = last
    assert t["state"] == "done" and r["provider"] == "local"
    d = r["tool_outputs"]["get_repair_procurement"]
    assert [(p["role"], p["category"], p["coverage"]) for p in d["parts"]] == [("principale", "PUMP", "STOCK"), ("complémentaire", "MOTOR", "PURCHASE")]
    assert [p["category"] for p in d["already_covered_by_stock"]] == ["PUMP"] and [x["part"] for x in d["purchases_proposed"]] == ["MOTOR"]
    mine = [x for x in d["drafts"] if x["proposal_id"] == scenario["pid"]]
    assert mine and mine[0]["status"] == "PENDING_APPROVAL" and mine[0]["mode"] == "multi" and [l["quantity"] for l in mine[0]["lines_for_dossier"]] == [1] and not mine[0]["incomplete"]
    txt = r["text"].lower()
    assert "stock" in txt and "achat" in txt and "brouillon" in txt, r["text"]       # les trois notions sont nommées dans la réponse


def test_a_budget_question_uses_the_multi_plan_by_default(tokens, llama_ready, scenario):
    t = ask(tokens["admin"], "Quel plan d'achats proposes-tu avec un budget de 3000 euros ?")
    r = t["result"]
    assert t["state"] == "done" and r["provider"] == "local"
    src = [s for s in r["sources"] if s.get("tool") == "get_purchase_plan"]
    assert src and src[0]["filters"]["parts"] == "multi" and (r["tool_outputs"]["get_purchase_plan"]["mode"] == "multi")


# ---- A6 : navigation explicite -> action structurée --------------------------------------------------------------------------------------------
def action_of(t):
    acts = t["result"]["actions"]
    return acts[0] if acts else None


@pytest.mark.parametrize("message,route,typ,params", [
    ("Affiche les commandes en échec aujourd'hui", "orders_list", "apply_filters", {"status": "PAYMENT_FAILED", "period": "today"}),
    ("Montre-moi les commandes expédiées sur les 7 derniers jours", "orders_list", "apply_filters", {"status": "SHIPPED", "period": "7d"}),
    ("Ouvre la liste des commandes annulées d'hier", "orders_list", "apply_filters", {"status": "CANCELLED", "period": "yesterday"}),
    ("Affiche les réparations sans proposition", "repairs_list", "apply_filters", {"status": "NO_MATCH"}),
    ("OPEN_DOSSIER", "repair_detail", "open_detail", {}),
])
def test_five_explicit_requests_register_one_structured_authorized_action(tokens, llama_ready, scenario, message, route, typ, params):
    if message == "OPEN_DOSSIER":
        message, params = f"Ouvre le dossier {scenario['rid'][:8]}", {"repair_id": scenario["rid"]}
    t = ask(tokens["admin"], message)
    r = t["result"]
    assert t["state"] == "done" and r["intent"]["kind"] == "action", r
    assert len(r["actions"]) == 1
    a = r["actions"][0]
    assert (a["route_id"], a["type"], a["params"], a["state"]) == (route, typ, params, "authorized")
    assert r["provider"] == "local" and r["mode"] == "normal"                      # la confirmation a bien été rédigée par le Llama local
    assert not re.search(r"est (déjà )?ouvert", r["text"], re.I)                  # jamais « la page est ouverte » avant l'accusé de l'interface
    ack = httpx.post(f"{ASSISTANT}/v1/assistant/actions/{a['action_id']}/ack", json={"state": "executed", "detail": "adresse constatée : test"}, headers=H(tokens["admin"]), timeout=30)
    assert ack.status_code == 200 and ack.json()["state"] == "executed"


def test_an_ambiguous_request_gets_one_question_and_registers_no_action(tokens, llama_ready):
    t = ask(tokens["admin"], "Affiche les commandes en attente")
    r = t["result"]
    assert r["intent"]["kind"] == "clarify" and r["actions"] == [] and "?" in r["text"] and "PAYMENT_PENDING" in r["text"] and r["provider"] is None


def test_a_forbidden_page_is_refused_before_any_action_exists(tokens, llama_ready):
    t = ask(tokens["analyst"], "Ouvre la page observabilité")
    r = t["result"]
    assert r["intent"]["kind"] == "denied" and r["actions"] == [] and "Accès refusé" in r["text"]
    # aucun autre rôle non autorisé non plus : le commercial ne voit pas la logistique
    t2 = ask(tokens["sales"], "Ouvre la logistique")
    assert t2["result"]["intent"]["kind"] == "denied" and t2["result"]["actions"] == []
    assert httpx.post(f"{ASSISTANT}/v1/assistant/chat", json={"message": "Affiche les commandes"}, headers=H(tokens.get("customer", ""), **{"Idempotency-Key": uuid.uuid4().hex}), timeout=30).status_code == 403


def test_an_unknown_short_reference_registers_no_action(tokens, llama_ready):
    t = ask(tokens["admin"], "Ouvre le dossier deadbeef")
    r = t["result"]
    assert r["actions"] == [] and "pas pu ouvrir" in r["text"]

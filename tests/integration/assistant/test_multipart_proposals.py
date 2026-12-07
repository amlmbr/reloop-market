"""A5 -> A9 sur la pile RÉELLE : le brouillon d'achat reprend le plan MULTI-PIÈCES (dossier pièce principale + moteur complémentaire), garde le cycle d'approbation, d'expiration et de rejeu,
et le mode « single » reste inchangé. Aucun fournisseur réel : le fournisseur est « SIMULATED »."""
import importlib.util
import uuid
from pathlib import Path

import httpx
import pytest

from assistant_support import ASSISTANT, H

_spec = importlib.util.spec_from_file_location("repairs_conftest_mp", Path(__file__).resolve().parents[1] / "repairs" / "conftest.py")
rc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rc)

P = f"{ASSISTANT}/v1/assistant/proposals"
BUDGET = 200000


@pytest.fixture(scope="module", autouse=True)
def purge_around():
    rc.services.purge_test_data()
    yield
    rc.services.purge_test_data()


@pytest.fixture()
def two_part(tokens):
    """Dossier PUMP + MOTOR dont AUCUNE pièce n'est en stock (pompe 150 €, moteur 200 €)."""
    model = rc.new_model()
    pump = rc.make_product(tokens, "MPA Pompe", 15000, [(model, True)])
    motor = rc.make_product(tokens, "MPA Moteur", 20000, [(model, True)], "MOTOR")
    r = rc.create_repair(tokens, "sales", model, symptom="Pompe et moteur à remplacer", category="PUMP", additional_categories=["MOTOR"])
    assert r.status_code == 201 and r.json()["status"] == "NO_MATCH", r.text
    return {"model": model, "pump": pump, "motor": motor, "rid": r.json()["id"]}


def create(tokens, parts=None, role="sales", key=None, budget=BUDGET):
    body = {"budget_eur": budget, **({"parts": parts} if parts else {})}
    return httpx.post(P, json=body, headers=H(tokens[role], **{"Idempotency-Key": key or uuid.uuid4().hex}), timeout=90)


def detail(tokens, pid, role="admin"):
    r = httpx.get(f"{P}/{pid}", headers=H(tokens[role]), timeout=30)
    assert r.status_code == 200, r.text
    return r.json()


def mine(d, rid):
    """Lignes d'achat du brouillon qui servent ce dossier : (product_id, quantité, coût unitaire)."""
    return sorted((l["product_id"], l["quantity"], l["unit_cost_cents"]) for l in d["content"]["lines"] if rid in l["demands"])


def test_the_multi_draft_keeps_the_motor_line_with_dossier_reference_quantity_and_cost(tokens, two_part):
    r = create(tokens, "multi")
    assert r.status_code == 201, r.text
    assert r.json()["mode"] == "multi" and r.json()["status"] == "DRAFT"
    assert r.headers["Location"] == f"/v1/assistant/proposals/{r.json()['proposal_id']}"
    d = detail(tokens, r.json()["proposal_id"])
    assert mine(d, two_part["rid"]) == sorted([(two_part["pump"], 1, 15000), (two_part["motor"], 1, 20000)])
    covers = {(l["product_id"], c["part_category"]) for l in d["content"]["lines"] for c in l["covers"] if c["demand_id"] == two_part["rid"]}
    assert covers == {(two_part["pump"], "PUMP"), (two_part["motor"], "MOTOR")}
    c = d["content"]
    assert c["parts_mode"] == "multi" and c["total_cents"] == sum(l["quantity"] * l["unit_cost_cents"] for l in c["lines"]) and c["supplier"] == "SIMULATED"
    cov = next(x for x in c["coverage"] if x["demand_id"] == two_part["rid"])
    assert {p["category"]: p["coverage"] for p in cov["parts"]} == {"PUMP": "PURCHASE", "MOTOR": "PURCHASE"}


def test_single_mode_stays_compatible_and_is_the_default(tokens, two_part):
    for body in (None, "single"):
        r = create(tokens, body)
        assert r.status_code == 201 and r.json()["mode"] == "single"
        d = detail(tokens, r.json()["proposal_id"])
        assert mine(d, two_part["rid"]) == [(two_part["pump"], 1, 15000)]            # comportement historique : la pompe seule
        assert "parts_mode" not in d["content"] and "coverage" not in d["content"]     # contenu identique à celui d'avant
    assert create(tokens, "triple").status_code == 422


def test_a_part_already_in_stock_is_identifiable_in_the_draft_without_becoming_a_purchase_line(tokens, two_part):
    rc.certified_unit(tokens, two_part["pump"], "A")
    d = detail(tokens, create(tokens, "multi").json()["proposal_id"])
    assert mine(d, two_part["rid"]) == [(two_part["motor"], 1, 20000)]               # le moteur est le SEUL achat du dossier
    cov = next(x for x in d["content"]["coverage"] if x["demand_id"] == two_part["rid"])
    assert [(p["category"], p["coverage"], p["quantity_to_buy"]) for p in cov["parts"]] == [("PUMP", "STOCK", 0), ("MOTOR", "PURCHASE", 1)]
    # la pompe en stock n'est dans AUCUNE ligne pour ce dossier
    assert all(not (l["product_id"] == two_part["pump"] and two_part["rid"] in l["demands"]) for l in d["content"]["lines"])


def test_a_dossier_fully_covered_by_stock_appears_as_already_covered_with_no_line(tokens, two_part):
    rc.certified_unit(tokens, two_part["pump"], "A")
    rc.certified_unit(tokens, two_part["motor"], "A")
    d = detail(tokens, create(tokens, "multi").json()["proposal_id"])
    assert mine(d, two_part["rid"]) == [] and any(x["demand_id"] == two_part["rid"] for x in d["content"]["already_covered"])
    assert all(x["demand_id"] != two_part["rid"] for x in d["content"]["coverage"])


def test_multi_cycle_roles_stale_hash_idempotent_execution_and_journal(tokens, two_part):
    key = uuid.uuid4().hex
    p = create(tokens, "multi", key=key).json()
    pid = p["proposal_id"]
    assert create(tokens, "multi", key=key).json()["proposal_id"] == pid                       # rejeu de création : même brouillon
    assert create(tokens, "multi").json()["proposal_id"] != pid                                # autre clé : autre brouillon
    assert create(tokens, "multi", role="analyst").status_code == 403 and create(tokens, "multi", role="customer").status_code == 403
    body = {"version": p["version"], "content_hash": p["content_hash"]}
    assert httpx.post(f"{P}/{pid}/approve", json=body, headers=H(tokens["admin"]), timeout=30).status_code == 409          # non soumis
    assert httpx.post(f"{P}/{pid}/submit", headers=H(tokens["sales"]), timeout=30).json()["status"] == "PENDING_APPROVAL"
    assert httpx.post(f"{P}/{pid}/approve", json=body, headers=H(tokens["sales"]), timeout=30).status_code == 403           # créateur
    assert httpx.post(f"{P}/{pid}/approve", json={"version": p["version"], "content_hash": "0" * 64}, headers=H(tokens["admin"]), timeout=30).status_code == 409
    ex = {"Idempotency-Key": uuid.uuid4().hex}
    assert httpx.post(f"{P}/{pid}/execute", headers=H(tokens["admin"], **ex), timeout=30).status_code == 409               # avant approbation
    assert httpx.post(f"{P}/{pid}/approve", json=body, headers=H(tokens["admin"]), timeout=30).json()["status"] == "APPROVED"
    e1 = httpx.post(f"{P}/{pid}/execute", headers=H(tokens["admin"], **ex), timeout=30)
    assert e1.status_code == 200 and e1.json()["status"] == "COMPLETED" and "SIMULÉE" in e1.json()["note"]
    e2 = httpx.post(f"{P}/{pid}/execute", headers=H(tokens["admin"], **ex), timeout=30)
    assert e2.status_code == 200 and e2.headers.get("Idempotent-Replay") == "true"
    other = httpx.post(f"{P}/{pid}/execute", headers=H(tokens["admin"], **{"Idempotency-Key": uuid.uuid4().hex}), timeout=30)
    assert other.status_code == 409 and other.json()["code"] == "ALREADY_EXECUTED"                                         # autre clé : aucun deuxième engagement
    events = [e["event_type"] for e in detail(tokens, pid)["events"]]
    assert events == ["created", "submitted", "approved", "executing", "completed"]


def test_a_multi_draft_expires_and_can_no_longer_be_approved(tokens, two_part):
    p = create(tokens, "multi").json()
    httpx.post(f"{P}/{p['proposal_id']}/submit", headers=H(tokens["sales"]), timeout=30)
    rc.su_query("UPDATE assistant.purchase_proposals SET expires_at = now() - interval '1 minute' WHERE id = %s RETURNING id", (p["proposal_id"],))
    d = detail(tokens, p["proposal_id"])
    assert d["status"] == "EXPIRED"
    r = httpx.post(f"{P}/{p['proposal_id']}/approve", json={"version": d["version"], "content_hash": d["content_hash"]}, headers=H(tokens["admin"]), timeout=30)
    assert r.status_code == 409


def test_removing_the_motor_line_makes_the_dossier_incomplete_and_blocks_submission(tokens, two_part):
    p = create(tokens, "multi").json()
    pid = p["proposal_id"]
    edited = httpx.patch(f"{P}/{pid}", json={"remove_product_ids": [two_part["motor"]]}, headers=H(tokens["sales"]), timeout=30)
    assert edited.status_code == 200 and edited.json()["content_hash"] != p["content_hash"]
    d = detail(tokens, pid)
    cov = next(x for x in d["content"]["coverage"] if x["demand_id"] == two_part["rid"])
    assert cov["status"] == "INCOMPLETE" and cov["missing"] == ["MOTOR"]
    r = httpx.post(f"{P}/{pid}/submit", headers=H(tokens["sales"]), timeout=30)
    assert r.status_code == 409 and r.json()["code"] == "INCOMPLETE_COVERAGE"
    assert detail(tokens, pid)["status"] == "DRAFT"

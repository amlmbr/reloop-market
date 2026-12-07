"""Brouillons d'achat (A9) sur la pile RÉELLE : création depuis le plan d'achats (A5), approbation liée à l'empreinte, séparation des rôles, exécution SIMULÉE idempotente.
Aucun fournisseur réel n'est contacté : le fournisseur est « SIMULATED »."""
import importlib.util
import uuid
from pathlib import Path

import httpx
import pytest

from assistant_support import ASSISTANT, H

_spec = importlib.util.spec_from_file_location("repairs_conftest", Path(__file__).resolve().parents[1] / "repairs" / "conftest.py")
rc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rc)

P = f"{ASSISTANT}/v1/assistant/proposals"


@pytest.fixture(scope="module", autouse=True)
def purge_around():
    rc.services.purge_test_data()
    yield
    rc.services.purge_test_data()


@pytest.fixture()
def waiting(tokens):
    model = rc.new_model()
    pid = rc.make_product(tokens, "ASSIST Pompe à acheter", 15000, [(model, True)])
    r = rc.create_repair(tokens, "sales", model, symptom="Pompe hors service")
    assert r.status_code == 201 and r.json()["status"] == "NO_MATCH", r.text
    return {"model": model, "product_id": pid, "repair_id": r.json()["id"]}


def create(tokens, role="sales", budget=5000, key=None):
    return httpx.post(P, json={"budget_eur": budget}, headers=H(tokens[role], **{"Idempotency-Key": key or uuid.uuid4().hex}), timeout=60)


def test_roles_that_may_not_prepare_a_draft_are_refused(tokens):
    assert create(tokens, "analyst").status_code == 403
    assert create(tokens, "customer").status_code == 403
    assert httpx.post(P, json={"budget_eur": 100}, headers={"Idempotency-Key": "x" * 10}, timeout=15).status_code == 401


def test_full_lifecycle_with_hash_binding_and_role_separation(tokens, waiting):
    key = uuid.uuid4().hex
    r = create(tokens, "sales", key=key)
    assert r.status_code == 201, r.text
    p = r.json()
    assert p["status"] == "DRAFT" and p["supplier"].startswith("SIMULATED") and p["lines"] >= 1
    assert create(tokens, "sales", key=key).json()["proposal_id"] == p["proposal_id"]                    # rejeu : pas de second brouillon
    pid = p["proposal_id"]

    detail = httpx.get(f"{P}/{pid}", headers=H(tokens["analyst"]), timeout=15).json()                    # lecture seule pour l'analyste
    assert detail["content"]["lines"] and detail["content_hash"] == p["content_hash"] and detail["events"]

    # approuver un brouillon non soumis : refus d'état ; le créateur ne peut jamais approuver ; le rôle « sales » n'est pas approbateur
    body = {"version": p["version"], "content_hash": p["content_hash"]}
    assert httpx.post(f"{P}/{pid}/approve", json=body, headers=H(tokens["admin"]), timeout=15).status_code == 409
    assert httpx.post(f"{P}/{pid}/submit", headers=H(tokens["analyst"]), timeout=15).status_code == 403
    assert httpx.post(f"{P}/{pid}/submit", headers=H(tokens["sales"]), timeout=15).json()["status"] == "PENDING_APPROVAL"
    assert httpx.post(f"{P}/{pid}/approve", json=body, headers=H(tokens["sales"]), timeout=15).status_code == 403

    # une empreinte différente (contenu modifié ou périmé) est refusée : l'approbation porte sur CE contenu exact
    stale = {"version": p["version"], "content_hash": "0" * 64}
    assert httpx.post(f"{P}/{pid}/approve", json=stale, headers=H(tokens["admin"]), timeout=15).status_code == 409

    # exécuter avant approbation : refus
    ex = {"Idempotency-Key": uuid.uuid4().hex}
    assert httpx.post(f"{P}/{pid}/execute", headers=H(tokens["admin"], **ex), timeout=15).status_code == 409

    ok = httpx.post(f"{P}/{pid}/approve", json=body, headers=H(tokens["admin"]), timeout=15)
    assert ok.status_code == 200 and ok.json()["status"] == "APPROVED"

    # seuls les administrateurs exécutent ; l'exécution est simulée et idempotente
    assert httpx.post(f"{P}/{pid}/execute", headers=H(tokens["sales"], **ex), timeout=15).status_code == 403
    e1 = httpx.post(f"{P}/{pid}/execute", headers=H(tokens["admin"], **ex), timeout=15)
    assert e1.status_code == 200 and "SIMULÉE" in e1.json()["note"] and e1.json()["status"] == "COMPLETED"
    e2 = httpx.post(f"{P}/{pid}/execute", headers=H(tokens["admin"], **ex), timeout=15)
    assert e2.status_code == 200 and e2.headers.get("Idempotent-Replay") == "true"
    events = [e["event_type"] for e in httpx.get(f"{P}/{pid}", headers=H(tokens["admin"]), timeout=15).json()["events"]]
    assert events.count("completed") == 1 and events.count("executing") == 1 and "approved" in events                                      # une seule exécution journalisée


def test_editing_a_draft_changes_the_hash_so_an_earlier_approval_view_becomes_stale(tokens, waiting):
    other_model = rc.new_model()
    rc.make_product(tokens, "ASSIST Moteur à acheter", 20000, [(other_model, True)])
    assert rc.create_repair(tokens, "sales", other_model, symptom="Moteur bloqué").json()["status"] == "NO_MATCH"
    p = create(tokens, "sales", budget=5000).json()
    if p["lines"] < 2:
        pytest.skip("un seul article financé : rien à retirer")
    before = httpx.get(f"{P}/{p['proposal_id']}", headers=H(tokens["sales"]), timeout=15).json()
    pids = [l["product_id"] for l in before["content"]["lines"]][:1]
    edited = httpx.patch(f"{P}/{p['proposal_id']}", json={"remove_product_ids": pids}, headers=H(tokens["sales"]), timeout=15)
    assert edited.status_code == 200 and edited.json()["content_hash"] != p["content_hash"] and edited.json()["version"] == p["version"] + 1
    stale = {"version": p["version"], "content_hash": p["content_hash"]}
    httpx.post(f"{P}/{p['proposal_id']}/submit", headers=H(tokens["sales"]), timeout=15)
    assert httpx.post(f"{P}/{p['proposal_id']}/approve", json=stale, headers=H(tokens["admin"]), timeout=15).status_code == 409


def test_a_rejected_draft_cannot_be_approved_or_executed(tokens, waiting):
    p = create(tokens, "sales").json()
    rj = httpx.post(f"{P}/{p['proposal_id']}/reject", json={"note": "budget insuffisant"}, headers=H(tokens["admin"]), timeout=15)
    assert rj.status_code == 200 and rj.json()["status"] == "REJECTED"
    body = {"version": p["version"], "content_hash": p["content_hash"]}
    assert httpx.post(f"{P}/{p['proposal_id']}/approve", json=body, headers=H(tokens["admin"]), timeout=15).status_code == 409
    assert httpx.post(f"{P}/{p['proposal_id']}/execute", headers=H(tokens["admin"], **{"Idempotency-Key": uuid.uuid4().hex}), timeout=15).status_code == 409

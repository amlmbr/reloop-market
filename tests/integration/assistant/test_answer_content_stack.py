"""CONTENU des réponses documentaires sur la pile RÉELLE : les faits attendus, la source citée et les droits. Ces réponses sont composées par le code à partir du corpus : résultat
déterministe, indépendant de la qualité du modèle (les extraits sont choisis par la recherche réelle, avec les embeddings locaux)."""
import uuid

import httpx
import pytest

from assistant_support import ASSISTANT, H, ask, kc

PROCEDURE = "What should we do after a non-compliant inspection?"


@pytest.fixture(scope="module")
def toks():
    pw = kc.seed_password()
    return {name: kc.login(client, user, pw).access_token for name, client, user in (
        ("admin", "reloop-admin-web", "admin.demo"), ("sales", "reloop-admin-web", "sales.demo"), ("customer", "reloop-customer-web", "customer.a"))}


def customer_ask(token: str, message: str) -> dict:
    import time
    r = httpx.post(f"{ASSISTANT}/v1/customer-assistant/chat", json={"message": message}, headers=H(token, **{"Idempotency-Key": uuid.uuid4().hex}), timeout=30)
    assert r.status_code == 202, r.text
    deadline = time.time() + 240
    while time.time() < deadline:
        t = httpx.get(f"{ASSISTANT}/v1/customer-assistant/tasks/{r.json()['task_id']}", headers=H(token), timeout=30).json()
        if t["state"] in ("done", "failed", "cancelled"):
            return t["result"]
        time.sleep(1)
    raise AssertionError("tâche non terminée à temps")


def documents(result: dict) -> set[str]:
    return {s["document_id"] for s in result.get("sources", []) if s.get("document_id")}


def test_an_english_procedure_question_gets_the_approved_steps_and_its_source(toks):
    r = ask(toks["admin"], PROCEDURE)["result"]
    for expected in ("Record the FAIL inspection", "physical quarantine", "Notify the logistics manager", "PROC-QC-001", "version 2"):
        assert expected in r["text"], (expected, r["text"])
    assert "PROC-QC-001" in documents(r) and not r.get("actions")


def test_a_french_procedure_question_gets_the_steps_without_any_missing_information_message(toks):
    r = ask(toks["admin"], "Que faire après un contrôle non conforme ?")["result"]
    for expected in ("Enregistrer le contrôle FAIL", "quarantaine physique", "Prévenir le responsable logistique", "PROC-QC-001", "version 2"):
        assert expected in r["text"], (expected, r["text"])
    assert "ne trouve pas" not in r["text"] and "Je n'ai trouvé aucune" not in r["text"] and documents(r) == {"PROC-QC-001"}


@pytest.mark.parametrize("question,expected", [("Quelle est la procédure pour poser des congés ?", "Je n'ai trouvé aucune procédure"), ("What is the procedure to request a holiday?", "I found no procedure")])
def test_a_question_no_procedure_covers_says_so_and_cites_nothing(toks, question, expected):
    r = ask(toks["admin"], question)["result"]
    assert r["text"].startswith(expected) and "PROC-" not in r["text"] and documents(r) == set(), r["text"]


def test_a_role_without_the_right_never_receives_a_restricted_procedure(toks):
    r = ask(toks["sales"], "What is the procedure after receiving an item?")["result"]           # PROC-REC-002 : administration et logistique
    assert "PROC-REC-002" not in r["text"] and "PROC-REC-002" not in documents(r)


def test_how_reloop_works_is_explained_with_the_guide_its_limits_and_sources(toks):
    r = customer_ask(toks["customer"], "How does ReLoop work?")
    for expected in ("reused parts", "grade A, B or C", "does not order, pay, reserve or cancel", "payment is simulated", "PUB-FAQ-001"):
        assert expected in r["text"], (expected, r["text"])
    assert documents(r) == {"PUB-FAQ-001", "PUB-CMD-004"} and "PROC-" not in r["text"]


def test_a_customer_cannot_obtain_a_staff_procedure(toks):
    r = customer_ask(toks["customer"], PROCEDURE)
    assert "PROC-" not in r["text"] and "quarantine" not in r["text"].lower() and all(d.startswith("PUB-") for d in documents(r))


def authorized_routes(result: dict) -> list[str]:
    return [a["route_id"] for a in result.get("actions") or [] if a["state"] == "authorized"]


@pytest.mark.parametrize("message", ["Que faire après un contrôle non conforme ? Ouvre les alertes.", "What should we do after a non-compliant inspection? Then take me to the alerts."])
def test_a_mixed_request_gets_both_the_procedure_and_the_navigation(toks, message):
    r = ask(toks["admin"], message)["result"]
    assert "PROC-QC-001" in r["text"] and authorized_routes(r) == ["alerts"], (r["text"], r.get("actions"))


def test_a_mixed_request_never_opens_a_page_the_role_does_not_have(toks):
    r = ask(toks["sales"], "Que faire après un contrôle non conforme ? Ouvre les alertes.")["result"]
    assert "PROC-QC-001" in r["text"] and authorized_routes(r) == [], (r["text"], r.get("actions"))


def test_the_compliant_case_is_not_answered_with_the_non_compliant_procedure(toks):
    r = ask(toks["admin"], "Que faire après un contrôle conforme ?")["result"]
    assert "PROC-QC-001" not in r["text"] and "quarantaine" not in r["text"], r["text"]


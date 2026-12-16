"""Contenu attendu des réponses documentaires : on vérifie les FAITS présents (étapes, limites, sources) et les droits, pas seulement la langue. Corpus réel, sans modèle ni réseau."""
import re
import tempfile
from pathlib import Path

import pytest

from app.services.agent import is_procedure_question
from app.services.docs import Corpus
from conftest import FakeGateway, MemoryRepo
from test_customer_assistant import NoModel, ask, customer_agent
from test_harness import Script, agent_for, start, text

ROOT = Path(__file__).resolve().parents[2] / "corpus"
CORPUS = Corpus(ROOT)


def run(coro):
    import asyncio
    return asyncio.run(coro)


def staff(question, roles=("logistics",)):
    repo = MemoryRepo()
    local = Script("local", [text("I suggest opening the repairs page.")])          # ce que faisait le petit modèle : une navigation au lieu de la procédure
    ag, user, _ = agent_for(local, repo, roles=roles)
    res, _, _ = run(start(repo, (ag, user), question))
    return res, local


# ---- procédure demandée en anglais ------------------------------------------------------------------------------------------------------
def test_the_english_procedure_question_gets_the_approved_steps_and_cites_the_procedure():
    res, local = staff("What should we do after a non-compliant inspection?")
    answer = res["text"]
    for expected in ("Record the FAIL inspection", "physical quarantine", "Notify the logistics manager", "supplier, recycling or internal spare part"):
        assert expected in answer, expected
    assert "PROC-QC-001" in answer and "version 2" in answer
    assert any(x.get("document_id") == "PROC-QC-001" for x in res["sources"])
    assert res["mode"] == "deterministic" and res["actions"] == [] and not local.seen          # aucune navigation, aucune rédaction par le modèle


def test_the_procedure_answer_respects_the_reading_rights_of_the_role():
    res, _ = staff("What is the procedure after receiving an item?", roles=("sales",))       # PROC-REC-002 : admin et logistique seulement
    assert "PROC-REC-002" not in res["text"] and not any(x.get("document_id") == "PROC-REC-002" for x in res["sources"])
    res, _ = staff("What is the procedure after receiving an item?", roles=("logistics",))
    assert "PROC-REC-002" in res["text"] and "awaiting inspection" in res["text"]


@pytest.mark.parametrize("message,expected", [
    ("What should we do after a non-compliant inspection?", True), ("How should I handle a non-compliant item?", True), ("Que faire après un contrôle non conforme ?", True),
    ("What should we do after order 12 failed?", False), ("Show me the procedure list", False), ("How are you?", False),
])
def test_a_pure_procedure_question_is_recognised_in_both_languages(message, expected):
    assert is_procedure_question(message) is expected


# ---- procédure demandée en français -------------------------------------------------------------------------------------------------------
def test_the_french_procedure_question_gets_the_steps_and_citation_without_any_missing_information_message():
    res, local = staff("Que faire après un contrôle non conforme ?")
    answer = res["text"]
    for expected in ("Enregistrer le contrôle FAIL", "quarantaine physique", "Prévenir le responsable logistique", "PROC-QC-001", "version 2"):
        assert expected in answer, expected
    assert "ne trouve pas" not in answer and "rien trouvé" not in answer and "Je n'ai trouvé aucune" not in answer
    assert {x["document_id"] for x in res["sources"] if x.get("document_id")} == {"PROC-QC-001"} and not local.seen and res["actions"] == []


@pytest.mark.parametrize("question,expected", [("Quelle est la procédure pour poser des congés ?", "Je n'ai trouvé aucune procédure"), ("What is the procedure to request a holiday?", "I found no procedure")])
def test_a_question_no_document_covers_says_so_and_cites_nothing(question, expected):
    res, local = staff(question)
    assert res["text"].startswith(expected) and "PROC-" not in res["text"]
    assert not [x for x in res["sources"] if x.get("document_id")] and not local.seen


def test_a_close_but_not_sufficient_semantic_score_is_not_presented_as_an_answer():
    from app.services.docs import answers
    hit = {"retrieval": "semantique", "score": 0.53, "title": "t", "section": "s", "excerpt": "x"}
    assert not answers(hit, "Que faire après un accident du travail ?") and answers({**hit, "score": 0.65}, "n'importe")


@pytest.mark.parametrize("question,expected", [("Que faire après un contrôle non conforme ?", True), ("Quelle est la procédure pour poser des congés ?", False)])
def test_when_the_writing_model_refuses_the_search_decides_whether_a_source_answers(question, expected):
    """Une question documentaire traitée par le modèle : si le modèle de rédaction répond « je ne trouve pas » à tort, le document approuvé est présenté sans message d'absence."""
    from app.services.rag_prompt import REFUSAL

    class Refuses:
        model = "redacteur"
        async def write(self, q, hits):
            return REFUSAL

    from app.clients.providers.base import ChatResult, ToolCall
    repo = MemoryRepo()
    search = ChatResult("", [ToolCall("c1", "search_authorized_documents", {"query": question})], "local", "m")
    ag, user, _ = agent_for(Script("local", [search, text("Voici ce que dit le document.")]), repo)
    ag.writer = Refuses()
    res, _, _ = run(start(repo, (ag, user), "Résume ce que disent les documents : " + question.replace("Que faire", "").replace("Quelle est la procédure pour", "")))
    if expected:
        assert "PROC-QC-001" in res["text"] and "quarantaine" in res["text"] and "ne trouve pas" not in res["text"]
    else:
        assert res["text"].startswith("Je n'ai trouvé aucune procédure") and "PROC-" not in res["text"]


# ---- demandes MIXTES : procédure ET action autorisée --------------------------------------------------------------------------------------
@pytest.mark.parametrize("message", [
    "Que faire après un contrôle non conforme ? Ouvre les alertes.", "Ouvre les alertes et dis-moi la procédure après un contrôle non conforme",
    "Que faire après un contrôle non conforme ? Puis va aux alertes.", "What is the procedure after a non-compliant inspection, and open the alerts page",
    "What should we do after a non-compliant inspection? Then take me to the alerts.",
])
def test_a_mixed_request_gets_both_the_sourced_procedure_and_the_authorized_navigation(message):
    repo = MemoryRepo()
    ag, user, _ = agent_for(Script("local", [text("Très bien.")] * 3), repo)
    res, _, _ = run(start(repo, (ag, user), message))
    assert "PROC-QC-001" in res["text"] and ("quarantaine" in res["text"] or "quarantine" in res["text"]), res["text"]
    assert [(a["route_id"], a["state"]) for a in repo.actions.values()] == [("alerts", "authorized")] and repo.proposals == {}


def test_in_a_mixed_request_a_forbidden_page_is_refused_while_the_readable_procedure_is_still_given():
    repo = MemoryRepo()
    ag, user, _ = agent_for(Script("local", [text("Très bien.")] * 3), repo, roles=("sales",))       # les ventes lisent PROC-QC-001 mais n'ont pas la page Alertes
    res, _, _ = run(start(repo, (ag, user), "Que faire après un contrôle non conforme ? Ouvre les alertes."))
    assert "PROC-QC-001" in res["text"] and "Accès refusé" in res["text"]
    assert not [a for a in repo.actions.values() if a["state"] == "authorized"] and repo.proposals == {}
    assert [(l["name"], l["status"]) for l in repo.tool_log] == [("propose_ui_action", "denied"), ("search_authorized_documents", "ok")]      # le refus reste tracé


def test_a_mixed_request_with_another_action_keeps_every_tool_and_still_gets_the_procedure():
    from app.services.agent import exposed_tools, split_mixed
    message = "Explique la procédure après un contrôle non conforme et génère le rapport hebdomadaire"
    names = {t.name for t in exposed_tools(agent_for(Script("local", []), MemoryRepo())[0].registry, frozenset({"logistics"}), message)}
    assert {"search_authorized_documents", "generate_report", "propose_ui_action"} <= names
    assert split_mixed(message) == ("Explique la procédure après un contrôle non conforme", ["génère le rapport hebdomadaire"])
    assert split_mixed("Montre-moi la procédure après un contrôle non conforme") == (None, [])
    assert split_mixed("Quelle est la procédure de réception et de certification ?") == (None, [])


# ---- proximité : le cas CONTRAIRE n'est pas présenté, le titre est toujours montré ---------------------------------------------------------
def test_the_opposite_case_is_never_presented_as_the_procedure():
    from app.services.docs import answers
    hit = {"retrieval": "semantique", "score": 0.77, "title": "Contrôle qualité non conforme d'un exemplaire", "section": "Que faire après un contrôle non conforme", "excerpt": "x"}
    assert answers(hit, "Que faire après un contrôle non conforme ?") and not answers(hit, "Que faire après un contrôle conforme ?")
    en = {**hit, "title": "Non-compliant quality inspection of an item", "section": "What to do after a non-compliant inspection"}
    assert answers(en, "What should we do after a non-compliant inspection?") and not answers(en, "What should we do after a compliant inspection?")


def test_the_presented_document_always_shows_its_title_and_how_it_was_chosen():
    res, _ = staff("Que faire après un contrôle non conforme ?")
    assert "« Contrôle qualité non conforme d'un exemplaire »" in res["text"] and any("vérifiez que son titre" in l for l in res["limits"])
    res, _ = staff("What should we do after a non-compliant inspection?")
    assert any("not reviewed by a person" in l for l in res["limits"]) and not any("approved" in l for l in res["limits"])


# ---- « How does ReLoop work? » ------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("question,expected,source_line", [
    ("How does ReLoop work?", ("reused parts", "grade A, B or C", "does not order, pay, reserve or cancel", "payment is simulated", "can change before your order"), "(Source: PUB-FAQ-001, version 2)"),
    ("Comment fonctionne ReLoop ?", ("pièces de réemploi", "grade A, B ou C", "il ne commande, ne paie, ne réserve et n'annule rien", "le paiement est simulé", "elle peut changer avant votre commande"),
     "(Source : PUB-FAQ-001, version 2)"),
])
def test_the_general_question_is_answered_with_the_guide_its_features_and_its_limits(question, expected, source_line):
    NoModel.calls = 0
    repo = MemoryRepo()
    res, _ = run(ask(customer_agent(FakeGateway(), repo), repo, question))
    for fragment in expected:
        assert fragment in res["text"], fragment
    assert source_line in res["text"] and "PUB-CMD-004" in res["text"] and NoModel.calls == 0
    assert {x["document_id"] for x in res["sources"] if x.get("document_id")} == {"PUB-FAQ-001", "PUB-CMD-004"}
    assert not re.search(r"PROC-\d|PROC-[A-Z]", res["text"])                                     # rien d'interne


def test_a_specific_english_help_question_is_answered_from_the_english_guide():
    repo = MemoryRepo()
    res, _ = run(ask(customer_agent(FakeGateway(), repo), repo, "How do I place a repair request?"))
    assert "equipment model" in res["text"] and "PUB-REP-002" in res["text"]


# ---- édition anglaise : même vérité que l'original -----------------------------------------------------------------------------------------
def test_each_english_document_matches_its_french_original():
    fr = {c.document_id: [] for c in CORPUS.chunks}
    en = {c.document_id: [] for c in CORPUS.translations["en"]}
    for c in CORPUS.chunks:
        fr[c.document_id].append(c)
    for c in CORPUS.translations["en"]:
        en[c.document_id].append(c)
    assert set(en) == set(fr), "chaque document a son édition anglaise"
    facts = lambda chunks: sorted(re.findall(r"\d+|\b(?:FAIL|PASS|LIV-[A-Z]+-X+)\b", " ".join(c.text for c in chunks)))
    for doc, chunks in fr.items():
        other = en[doc]
        assert len(other) == len(chunks) and {c.version for c in other} == {c.version for c in chunks}, f"{doc} : sections ou version différentes"
        assert [c.roles for c in other] == [c.roles for c in chunks], f"{doc} : droits différents"
        assert facts(other) == facts(chunks), f"{doc} : nombres ou codes différents"


def test_a_translation_can_neither_widen_the_rights_nor_outlive_its_original():
    tmp_path = Path(tempfile.mkdtemp(prefix="reloop-corpus-"))           # pas `tmp_path` : le dossier commun de pytest est parfois inaccessible sur Windows
    (tmp_path / "en").mkdir()
    head = "---\ndocument_id: {}\ntitle: t\nversion: 1\nroles: {}\n---\n## S\n{}\n"
    (tmp_path / "A.md").write_text(head.format("DOC-A", "admin", "secret réservé"), encoding="utf-8")
    (tmp_path / "en" / "A.md").write_text(head.format("DOC-A", "admin, customer", "restricted secret"), encoding="utf-8")
    (tmp_path / "en" / "B.md").write_text(head.format("DOC-B", "customer", "orphan"), encoding="utf-8")
    c = Corpus(tmp_path)
    assert c.sections("DOC-A", {"customer"}, "en") == [] and c.search("restricted secret", {"customer"}, lang="en") == []
    assert c.sections("DOC-B", {"customer"}, "en") == [] and c.sections("DOC-A", {"admin"}, "en")[0]["excerpt"] == "restricted secret"


# ---- secteurs : données du référentiel, pas trois valeurs écrites en dur -----------------------------------------------------------------------
def test_a_sector_added_to_the_referential_is_recognised_in_a_product_search():
    sent = []

    class Gateway(FakeGateway):
        async def request(self, method, path, token, *, params=None, json_body=None):
            if path.endswith("/referentials"):
                return {"sectors": [{"code": "MEDICAL", "label": "Matériel médical", "labelEn": "Medical equipment"}]}
            sent.append(json_body)
            return {"data": {"products": {"total": 0, "items": []}}}

    repo = MemoryRepo()
    run(ask(customer_agent(Gateway(), repo), repo, "Avez-vous une pompe disponible dans le secteur matériel médical ?"))
    assert sent and sent[0]["variables"]["f"]["sector"] == "MEDICAL", sent


def test_a_named_sector_never_changes_the_search_when_the_referential_cannot_be_read():
    from app.services.customer_agent import parse_customer_intent
    intent = parse_customer_intent("Avez-vous une pompe agricole disponible ?")
    assert intent["kind"] == "stock" and intent["args"]["sector"] == "AGRICULTURE"

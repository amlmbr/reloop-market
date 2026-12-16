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

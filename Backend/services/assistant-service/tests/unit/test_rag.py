"""Tests UNITAIRES du RAG : recherche par embeddings (simulés), droits avant classement, repli sur les mots-clés, vérification d'une réponse rédigée."""
import asyncio
from pathlib import Path

import httpx

from app.services.docs import Corpus
from app.services.rag_answer import RagWriter, checked, cited, present
from app.services.rag_prompt import REFUSAL, messages

DIRECTORY = Path(__file__).resolve().parents[2] / "corpus"


class Embedder:
    """Vecteur à deux dimensions : « parle d'approbation » ou non."""

    model = "essai"

    def __init__(self, broken=False):
        self.broken, self.seen = broken, []

    async def embed(self, texts):
        if self.broken:
            raise httpx.ConnectError("Ollama arrêté")
        self.seen += texts
        return [[1.0, 0.0] if "approuv" in t.lower() else [0.0, 1.0] for t in texts]


def find(corpus, question, roles):
    return asyncio.run(corpus.retrieve(question, roles, 3))


def test_semantic_search_filters_rights_before_ranking():
    corpus = Corpus(DIRECTORY, Embedder())
    staff = find(corpus, "Qui peut approuver ?", {"admin"})
    assert staff and staff[0]["document_id"] == "PROC-ACH-003" and staff[0]["retrieval"] == "semantique"
    assert all(h["document_id"].startswith("PUB-") for h in find(corpus, "Qui peut approuver ?", {"customer"}))
    assert find(corpus, "Qui peut approuver ?", {"service_account"}) == []


def test_embeddings_unavailable_falls_back_to_keywords_and_says_so():
    hits = find(Corpus(DIRECTORY, Embedder(broken=True)), "contrôle non conforme", {"logistics"})
    assert hits and all(h["retrieval"] == "mots-cles" for h in hits)


def test_nothing_close_enough_gives_no_source():
    assert find(Corpus(DIRECTORY, Embedder(), min_similarity=1.1), "approuver", {"admin"}) == []


HITS = [{"document_id": "PROC-ACH-003", "version": 1, "section": "Expiration", "excerpt": "Un brouillon non approuvé dans les 24 heures expire."}]


def test_a_written_answer_is_kept_only_with_its_source_and_no_invented_number():
    good = "Un brouillon expire après 24 heures.\n(Source : PROC-ACH-003, version 1)"
    assert checked(good, "Quand expire un brouillon ?", HITS) == good
    assert checked("Un brouillon expire après 48 heures. (Source : PROC-ACH-003, version 1)", "Quand ?", HITS) is None
    assert checked("Un brouillon expire après 24 heures.", "Quand ?", HITS) is None                 # sans source
    assert checked("Il expire. (Source : PROC-XYZ-999, version 1)", "Quand ?", HITS) is None         # source inventée
    assert checked(REFUSAL, "Quelle heure est-il ?", HITS) == REFUSAL
    assert checked("", "?", HITS) is None


def test_writer_sends_the_training_prompt_and_survives_an_outage():
    sent = {}

    def handler(request):
        import json
        sent.update(json.loads(request.content))
        return httpx.Response(200, json={"message": {"content": "24 heures. (Source : PROC-ACH-003, version 1)"}})

    writer = RagWriter("http://ollama", "modele", client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    assert asyncio.run(writer.write("Délai ?", HITS)).startswith("24 heures")
    assert sent["messages"] == messages("Délai ?", HITS) and sent["model"] == "modele"
    down = RagWriter("http://ollama", "modele", client=httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(500))))
    assert asyncio.run(down.write("Délai ?", HITS)) is None


def test_a_refusal_still_shows_the_closest_passage_and_says_it_may_not_answer():
    shown = present(REFUSAL, HITS)
    assert shown.startswith(REFUSAL) and "ne répond peut-être pas" in shown and "24 heures" in shown
    assert present("Réponse. (Source : PROC-ACH-003, version 1)", HITS).startswith("Réponse.")
    other = {"document_id": "PUB-FAQ-001", "version": 1, "section": "x", "excerpt": "y"}
    assert cited("(Source : PROC-ACH-003, version 1)", [other, *HITS])["document_id"] == "PROC-ACH-003"

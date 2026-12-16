"""Décision RÉELLEMENT prise par l'assistant (seuil ET règle du cas contraire, sur les 3 premiers passages) pour les questions de `mesure.py`. Lancer depuis Backend/services/assistant-service, Ollama démarré."""
import ast
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, ".")
from app.services.docs import Corpus, OllamaEmbedder, answers

source = (Path(__file__).parent / "mesure.py").read_text(encoding="utf-8")
sets = {n.targets[0].id: ast.literal_eval(n.value) for n in ast.parse(source).body if isinstance(n, ast.Assign) and n.targets[0].id in ("Q", "NEAR")}
corpus = Corpus(Path("corpus"), OllamaEmbedder("http://127.0.0.1:11434", "bge-m3"))


async def shown(question: str, lang: str) -> str | None:
    hits = await corpus.retrieve(question, frozenset({"admin"}), limit=3, lang=lang)
    return next((h["document_id"] for h in hits if answers(h, question)), None)


async def main() -> None:
    covered = off = near = 0
    for lang, items in sets["Q"].items():
        for relevant, q in items:
            doc = await shown(q, lang)
            covered += bool(relevant and doc)
            off += bool(not relevant and doc)
    for lang, items in sets["NEAR"].items():
        for q in items:
            doc = await shown(q, lang)
            near += bool(doc)
            print(f"{lang} {doc or 'aucun':12} <- {q}")
    print(f"couvertes présentées : {covered}/11 ; hors sujet présentées : {off}/11 ; voisines non couvertes présentées : {near}/12")


asyncio.run(main())

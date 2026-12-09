#!/usr/bin/env python3
"""Mesure la recherche documentaire : mots-clés contre embeddings, sur des questions reformulées et des questions hors sujet.

    python Backend/services/assistant-service/ml/eval_rag.py [--model bge-m3] [--url http://127.0.0.1:11434]

Le seuil de similarité est choisi sur les questions d'entraînement ; les chiffres affichés viennent des questions de MESURE, jamais utilisées pour régler.
Exige Ollama avec le modèle d'embedding.
"""
from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
from app.services.docs import Corpus, OllamaEmbedder  # noqa: E402
from questions import OUT_OF_SCOPE_EVAL, OUT_OF_SCOPE_TRAIN, SECTIONS  # noqa: E402

ROLES = {"admin", "customer"}        # toutes les sections sont candidates : le cas le plus difficile
THRESHOLDS = [0.40, 0.45, 0.48, 0.50, 0.52, 0.55, 0.58, 0.60]


class Cached(OllamaEmbedder):
    """Chaque texte n'est calculé qu'une fois : le réglage du seuil repose les mêmes questions."""

    def __init__(self, url: str, model: str):
        super().__init__(url, model)
        self.seen: dict[str, list[float]] = {}

    async def embed(self, texts: list[str]) -> list[list[float]]:
        new = [t for t in texts if t not in self.seen]
        if new:
            self.seen.update(zip(new, await super().embed(new)))
        return [self.seen[t] for t in texts]


async def measure(corpus: Corpus, part: int, noise: list[str], semantic: bool) -> dict:
    first = three = total = 0
    for doc, section, _, train, held, _ in SECTIONS:
        for question in (train, held)[part]:
            hits = await corpus.retrieve(question, ROLES, 3) if semantic else corpus.search(question, ROLES, 3)
            found = [(h["document_id"], h["section"]) for h in hits]
            total += 1
            first += found[:1] == [(doc, section)]
            three += (doc, section) in found
    answered = 0
    for question in noise:
        answered += bool(await corpus.retrieve(question, ROLES, 3) if semantic else corpus.search(question, ROLES, 3))
    return {"questions": total, "bon_en_premier": first / total, "bon_dans_les_3": three / total, "hors_sujet_avec_reponse": answered / len(noise), "hors_sujet": len(noise)}


def show(name: str, m: dict) -> None:
    print(f"{name:34s} bon en 1er {m['bon_en_premier']:6.1%}   dans les 3 {m['bon_dans_les_3']:6.1%}   hors sujet qui obtient une source {m['hors_sujet_avec_reponse']:6.1%}"
          f"   ({m['questions']} questions, {m['hors_sujet']} hors sujet)")


async def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model", default="bge-m3")
    ap.add_argument("--url", default="http://127.0.0.1:11434")
    args = ap.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    embedder = Cached(args.url, args.model)
    corpus = Corpus(HERE.parent / "corpus", embedder)
    await embedder.embed([q for s in SECTIONS for q in s[3] + s[4]] + OUT_OF_SCOPE_TRAIN + OUT_OF_SCOPE_EVAL)   # en un seul lot

    print("réglage du seuil (questions d'entraînement) :")
    best = None
    for threshold in THRESHOLDS:
        corpus.min_similarity = threshold
        m = await measure(corpus, 0, OUT_OF_SCOPE_TRAIN, True)
        balance = m["bon_dans_les_3"] - m["hors_sujet_avec_reponse"]
        show(f"  seuil {threshold:.2f}", m)
        if best is None or balance > best[0]:
            best = (balance, threshold)
    corpus.min_similarity = best[1]
    print(f"\nseuil retenu : {best[1]:.2f}\n\nmesure (questions jamais utilisées pour régler) :")
    show("mots-clés (avant)", await measure(corpus, 1, OUT_OF_SCOPE_EVAL, False))
    show(f"embeddings {args.model}", await measure(corpus, 1, OUT_OF_SCOPE_EVAL, True))


if __name__ == "__main__":
    asyncio.run(main())

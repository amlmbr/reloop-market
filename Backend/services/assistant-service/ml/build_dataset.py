#!/usr/bin/env python3
"""Construit les données du fine-tuning et celles de l'évaluation, à partir du corpus et de ml/questions.py.

    python Backend/services/assistant-service/ml/build_dataset.py        # écrit ml/data/train.jsonl, val.jsonl et eval.jsonl

Deux défauts de la première version (ADR-027) sont traités ici :
- le modèle RÉCITAIT des paragraphes entiers : la réponse attendue est maintenant la ou les PHRASES du passage qui répondent à la question
  (choisies par similarité d'embedding), donc il apprend à sélectionner, pas à réciter ;
- il refusait à tort environ une fois sur cinq, et ne refusait pas les sujets VOISINS sans réponse (garantie, frais de livraison…) : les refus d'entraînement
  portent sur des questions hors sujet, voisines, ou dont le bon extrait manque, en proportion limitée.

Entraînement : questions `train` des sections non mises de côté (la dernière de chaque section sert à la VALIDATION, pour arrêter l'entraînement au bon moment).
Évaluation : questions `eval` uniquement (jamais vues), dont celles de sections entièrement mises de côté. Exige Ollama (embeddings). Déterministe.
"""
from __future__ import annotations

import asyncio
import json
import random
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(ROOT / "Backend" / "data" / "database" / "seeds"))
import dataset  # noqa: E402  (catalogue de démonstration)
from app.services.docs import Corpus, OllamaEmbedder  # noqa: E402
from app.services.rag_prompt import REFUSAL, messages  # noqa: E402
from questions import NEAR_MISS_EVAL, NEAR_MISS_TRAIN, OUT_OF_SCOPE_EVAL, OUT_OF_SCOPE_TRAIN, SECTIONS  # noqa: E402

ROLES = {"admin", "customer"}
OUT = HERE / "data"
SENTENCE = re.compile(r"(?<=[.!?»])\s+(?=[A-ZÉÈÀÂ«\d(])")


def excerpt(corpus: Corpus, doc: str, section: str) -> dict:
    c = next(c for c in corpus.chunks if c.document_id == doc and c.section == section)
    return {"document_id": c.document_id, "version": c.version, "section": c.section, "excerpt": c.text[:700]}


def answer(text: str, e: dict) -> str:
    return f"{text}\n(Source : {e['document_id']}, version {e['version']})"


async def targeted(embedder: OllamaEmbedder, question: str, text: str) -> str:
    """La ou les deux phrases du passage les plus proches de la question (la seconde seulement si elle est presque aussi proche et que le total reste court)."""
    parts = [s.strip() for s in SENTENCE.split(text) if s.strip()]
    if len(parts) <= 1:
        return text
    vectors = await embedder.embed([question] + parts)
    sims = [sum(a * b for a, b in zip(vectors[0], v)) for v in vectors[1:]]
    order = sorted(range(len(parts)), key=lambda i: -sims[i])
    chosen = [order[0]]
    if sims[order[1]] >= sims[order[0]] - 0.04 and len(parts[order[0]]) + len(parts[order[1]]) <= 380:
        chosen.append(order[1])
    return " ".join(parts[i] for i in sorted(chosen))


async def context(corpus: Corpus, rng: random.Random, question: str, wanted: tuple[str, str] | None, held: set) -> list[dict]:
    """Trois extraits comme en service. `wanted` doit y être ; sans `wanted`, il ne doit pas y en avoir un qui réponde. Les sections mises de côté n'entrent pas dans l'entraînement."""
    hits = await corpus.retrieve(question, ROLES, 6)
    banned = held | ({wanted} if wanted else set())
    pool = [h for h in hits if (h["document_id"], h["section"]) not in banned]
    others = [c for c in corpus.chunks if (c.document_id, c.section) not in banned and not any(c.section == p["section"] for p in pool)]
    while len(pool) < 3:
        c = rng.choice(others)
        pool.append(excerpt(corpus, c.document_id, c.section))
    picked = pool[:2] + ([excerpt(corpus, *wanted)] if wanted else pool[2:3])
    rng.shuffle(picked)
    return picked


def catalogue_examples(rng: random.Random, count: int) -> list[dict]:
    """Apprendre à lire un fait dans un extrait (prix, équipements) et à refuser quand l'extrait n'en parle pas (garantie)."""
    products = dataset.build_products() + dataset.build_extra_sector_products()
    out = []
    for p in rng.sample(products, len(products)) * 4:
        models = ", ".join(c["equipment_model"] for c in p["compatibility"]) or "aucun renseigné"
        price = f"{p['price_cents'] / 100:.2f}".replace(".", ",")
        sheet = {"document_id": p["sku"], "version": 1, "section": "Fiche produit", "excerpt": f"{p['name']}. Prix : {price} €. Équipements compatibles : {models}."}
        question, reply = rng.choice([
            (f"Quel est le prix de {p['name']} ?", f"{p['name']} coûte {price} €."),
            (f"Avec quels équipements {p['name']} est-il compatible ?", f"Équipements compatibles : {models}."),
            (f"Combien vaut la référence {p['sku']} ?", f"La référence {p['sku']} coûte {price} €."),
            (f"Quelle garantie a {p['name']} ?", None),
        ])
        out.append({"messages": messages(question, [sheet]) + [{"role": "assistant", "content": answer(reply, sheet) if reply else REFUSAL}]})
        if len(out) == count:
            break
    return out


async def build() -> None:
    rng = random.Random(20261209)
    embedder = OllamaEmbedder("http://127.0.0.1:11434", "bge-m3")
    corpus = Corpus(HERE.parent / "corpus", embedder, min_similarity=0.0)
    held = {(d, s) for d, s, *_, aside in SECTIONS if aside}
    train, val, evaluation = [], [], []

    def example(question, excerpts, reply):
        return {"messages": messages(question, excerpts) + [{"role": "assistant", "content": reply}]}

    for doc, section, reference, questions, held_questions, aside in SECTIONS:
        e = excerpt(corpus, doc, section)
        if not aside:
            for question in questions[:-1]:
                reply = answer(await targeted(embedder, question, e["excerpt"]), e)
                for _ in range(2):                                                                                             # autre ordre, autres voisins
                    train.append(example(question, await context(corpus, rng, question, (doc, section), held), reply))
            question = questions[-1]                                                                                           # validation : jamais utilisée pour apprendre
            val.append(example(question, await context(corpus, rng, question, (doc, section), held), answer(await targeted(embedder, question, e["excerpt"]), e)))
            missing = [x for x in await context(corpus, rng, questions[0], None, held) if x["section"] != section]               # le bon extrait manque : refuser
            train.append(example(questions[0], missing, REFUSAL))
        for question in held_questions:
            evaluation.append({"kind": "section_jamais_vue" if aside else "section_vue", "question": question, "expected_document": doc,
                               "reference": await targeted(embedder, question, e["excerpt"]), "excerpts": await context(corpus, rng, question, (doc, section), set())})
        evaluation.append({"kind": "extrait_manquant", "question": held_questions[0], "expected_document": None, "reference": REFUSAL,
                           "excerpts": [x for x in await context(corpus, rng, held_questions[0], None, set()) if x["section"] != section]})
    for question in OUT_OF_SCOPE_TRAIN:
        train.append(example(question, await context(corpus, rng, question, None, held), REFUSAL))
    for question in NEAR_MISS_TRAIN[:-4]:
        train.append(example(question, await context(corpus, rng, question, None, held), REFUSAL))
    for question in NEAR_MISS_TRAIN[-4:]:
        val.append(example(question, await context(corpus, rng, question, None, held), REFUSAL))
    for question in OUT_OF_SCOPE_EVAL:
        evaluation.append({"kind": "hors_sujet", "question": question, "expected_document": None, "reference": REFUSAL, "excerpts": await context(corpus, rng, question, None, set())})
    for question in NEAR_MISS_EVAL:
        evaluation.append({"kind": "voisin_sans_reponse", "question": question, "expected_document": None, "reference": REFUSAL, "excerpts": await context(corpus, rng, question, None, set())})
    train += catalogue_examples(rng, 100)
    rng.shuffle(train)

    OUT.mkdir(exist_ok=True)
    for name, rows in (("train", train), ("val", val), ("eval", evaluation)):
        (OUT / f"{name}.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8", newline="\n")
    from collections import Counter
    refusals = sum(r["messages"][-1]["content"] == REFUSAL for r in train)
    print(f"entraînement : {len(train)} exemples dont {refusals} refus ({refusals / len(train):.0%}) ; validation : {len(val)} ; évaluation :", dict(Counter(r["kind"] for r in evaluation)))


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    asyncio.run(build())

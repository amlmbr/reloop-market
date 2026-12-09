"""Entraîne le modèle « souvent acheté avec » : une représentation (vecteur) par produit, apprise par descente de gradient sur les paniers
(skip-gram avec échantillonnage négatif, « item2vec »). Compare ensuite, sur des paniers jamais vus, à la popularité et au simple comptage.

    python Backend/services/repairs-service/ml/train_basket_model.py                       # paniers simulés (voir simulate_baskets.py)
    python …/train_basket_model.py --baskets paniers.json                                      # vrais paniers : liste de listes d'identifiants

Découpage chronologique : 70 % apprentissage, 15 % validation (choix des réglages), 15 % test (mesure finale, jamais utilisée pour choisir).
Sortie : app/resources/basket_model.json (vecteurs, réglages, mesures). Déterministe pour une graine donnée. Exige numpy ; le service, lui, n'en a pas besoin.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from collections import Counter
from datetime import datetime, timezone
from itertools import permutations, product
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
MODEL_PATH = HERE.parent / "app" / "resources" / "basket_model.json"
K = 5
NEGATIVES = 5


def sigmoid(x: np.ndarray) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-np.clip(x, -12, 12)))


def train(pairs: np.ndarray, items: int, dim: int, epochs: int, lr: float, noise: np.ndarray, seed: int) -> tuple[np.ndarray, np.ndarray, list[float]]:
    """Apprend deux vecteurs par produit : `inside` (produit du panier) et `outside` (produit à proposer). Renvoie aussi la perte par époque."""
    rng = np.random.default_rng(seed)
    inside = rng.normal(0, 0.1, (items, dim))
    outside = np.zeros((items, dim))
    losses = []
    for epoch in range(epochs):
        order = rng.permutation(len(pairs))
        rate = lr * (1 - 0.9 * epoch / epochs)
        total = 0.0
        for start in range(0, len(order), 64):
            batch = pairs[order[start:start + 64]]
            centre, context = batch[:, 0], batch[:, 1]
            negatives = rng.choice(items, size=(len(batch), NEGATIVES), p=noise)
            targets = np.concatenate([context[:, None], negatives], axis=1)            # 1 vrai produit + NEGATIVES au hasard
            labels = np.zeros(targets.shape)
            labels[:, 0] = 1
            v = inside[centre]                                                          # (lot, dim)
            u = outside[targets]                                                        # (lot, 1+neg, dim)
            predicted = sigmoid(np.einsum("bd,bkd->bk", v, u))
            total += float(-(labels * np.log(predicted + 1e-9) + (1 - labels) * np.log(1 - predicted + 1e-9)).sum())
            error = predicted - labels
            np.add.at(inside, centre, -rate * np.einsum("bk,bkd->bd", error, u))
            np.add.at(outside, targets.ravel(), -rate * (error[:, :, None] * v[:, None, :]).reshape(-1, dim))
        losses.append(total / len(pairs))
    return inside, outside, losses


def evaluate(baskets: list[list[int]], items: int, score) -> dict:
    """Pour chaque panier d'au moins 2 produits, on en cache un et on regarde s'il revient dans les K premiers propositions."""
    hits, gains, cases = 0, 0.0, 0
    for basket in baskets:
        if len(basket) < 2:
            continue
        for hidden in basket:
            seen = [i for i in basket if i != hidden]
            s = score(seen).copy()
            s[seen] = -np.inf
            rank = int((s > s[hidden]).sum()) + 1
            cases += 1
            if rank <= K:
                hits += 1
                gains += 1 / math.log2(rank + 1)
    return {f"hit_rate_at_{K}": round(hits / cases, 4), f"ndcg_at_{K}": round(gains / cases, 4), "cases": cases}


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--baskets", type=Path, help="fichier JSON de vrais paniers ; absent = paniers simulés")
    ap.add_argument("--count", type=int, default=4000, help="nombre de paniers simulés")
    ap.add_argument("--seed", type=int, default=20261208)
    ap.add_argument("--source", help="description des données (avec --baskets)")
    ap.add_argument("--out", type=Path, default=MODEL_PATH)
    args = ap.parse_args()

    if args.baskets:
        raw, source = json.loads(args.baskets.read_text(encoding="utf-8")), args.source or f"paniers fournis ({args.baskets.name})"
    else:
        from simulate_baskets import simulate
        raw, source = simulate(args.count, args.seed), "paniers SIMULÉS (ml/simulate_baskets.py) : aucune donnée de client réel"

    ids = sorted({i for b in raw for i in b})
    index = {pid: n for n, pid in enumerate(ids)}
    baskets = [[index[i] for i in b] for b in raw]
    n_train, n_valid = int(0.70 * len(baskets)), int(0.15 * len(baskets))
    train_set, valid_set, test_set = baskets[:n_train], baskets[n_train:n_train + n_valid], baskets[n_train + n_valid:]
    items = len(ids)

    counts = Counter(i for b in train_set for i in b)
    popularity = np.array([counts.get(i, 0) + 1 for i in range(items)], dtype=float)
    log_popularity = np.log(popularity / popularity.sum())
    noise = popularity ** 0.75
    noise /= noise.sum()
    pairs = np.array([p for b in train_set for p in permutations(b, 2)])
    cooccurrence = np.zeros((items, items))
    for a, b in pairs:
        cooccurrence[a, b] += 1

    def model_score(inside, outside, beta):
        return lambda seen: outside @ inside[seen].mean(axis=0) + beta * log_popularity

    best = None
    for dim, epochs, beta in product((8, 16, 32), (15, 40), (0.0, 0.5, 1.0)):
        inside, outside, losses = train(pairs, items, dim, epochs, 0.05, noise, args.seed)
        got = evaluate(valid_set, items, model_score(inside, outside, beta))
        if best is None or got[f"ndcg_at_{K}"] > best[0][f"ndcg_at_{K}"]:
            best = (got, dim, epochs, beta, inside, outside, losses)
    valid, dim, epochs, beta, inside, outside, losses = best

    rng = np.random.default_rng(args.seed)
    test = {
        "modele": evaluate(test_set, items, model_score(inside, outside, beta)),
        "comptage_achetes_ensemble": evaluate(test_set, items, lambda seen: cooccurrence[seen].sum(axis=0) + popularity / popularity.sum()),
        "popularite": evaluate(test_set, items, lambda seen: popularity.copy()),
        "hasard": evaluate(test_set, items, lambda seen: rng.random(items)),
    }
    artifact = {
        "version": f"item2vec-{datetime.now(timezone.utc):%Y%m%d}-seed{args.seed}",
        "trained_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "data_source": source,
        "data": {"baskets": len(baskets), "train": len(train_set), "validation": len(valid_set), "test": len(test_set), "products": items, "training_pairs": len(pairs)},
        "settings": {"dimension": dim, "epochs": epochs, "popularity_weight": beta, "negatives": NEGATIVES, "chosen_on": "validation", "validation": valid},
        "loss_per_epoch": [round(x, 4) for x in losses],
        "test": test,
        "product_ids": ids,
        "log_popularity": [round(float(x), 6) for x in log_popularity],
        "inside": [[round(float(x), 5) for x in row] for row in inside],
        "outside": [[round(float(x), 5) for x in row] for row in outside],
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(artifact, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"données : {source}")
    print(f"réglages retenus sur la validation : dimension {dim}, {epochs} époques, poids de popularité {beta}")
    print(f"perte d'apprentissage : {losses[0]:.3f} (1re époque) -> {losses[-1]:.3f} (dernière)")
    for name, m in test.items():
        print(f"test  {name:28s} hit@{K} {m[f'hit_rate_at_{K}']:.3f}   ndcg@{K} {m[f'ndcg_at_{K}']:.3f}   ({m['cases']} cas)")
    print(f"modèle écrit : {args.out}")


if __name__ == "__main__":
    main()

"""Utilisation du modèle « souvent acheté avec », appris par ml/train_basket_model.py. Fonctions pures, sans numpy : un produit scalaire par candidat.

Le modèle CLASSE, il ne décide pas de ce qui est proposable : la compatibilité et le stock sont vérifiés avant (voir recommendation_service).
Le score n'est pas une probabilité d'achat.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

MODEL_PATH = Path(__file__).resolve().parent.parent / "model" / "basket_model.json"


class BasketModel:
    def __init__(self, artifact: dict):
        self.version: str = artifact["version"]
        self.data_source: str = artifact["data_source"]
        self.index = {pid: n for n, pid in enumerate(artifact["product_ids"])}
        self.inside = artifact["inside"]
        self.outside = artifact["outside"]
        self.log_popularity = artifact["log_popularity"]
        self.popularity_weight: float = artifact["settings"]["popularity_weight"]

    def known(self, product_id: int) -> bool:
        return product_id in self.index

    def scores(self, basket: list[int], candidates: list[int]) -> dict[int, float]:
        """Score de chaque candidat connu pour ce panier. Vide si aucun produit du panier n'a été vu à l'entraînement : on ne devine pas."""
        seen = [self.inside[self.index[p]] for p in basket if p in self.index]
        if not seen:
            return {}
        centre = [sum(column) / len(seen) for column in zip(*seen)]
        out = {}
        for pid in candidates:
            n = self.index.get(pid)
            if n is not None and pid not in basket:
                out[pid] = sum(a * b for a, b in zip(centre, self.outside[n])) + self.popularity_weight * self.log_popularity[n]
        return out


@lru_cache(maxsize=1)
def load_model(path: Path = MODEL_PATH) -> BasketModel:
    return BasketModel(json.loads(path.read_text(encoding="utf-8")))

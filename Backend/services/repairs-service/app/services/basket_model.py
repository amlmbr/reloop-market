"""Utilisation du modèle « souvent acheté avec », appris par ml/train_basket_model.py. Fonctions pures, sans numpy : un produit scalaire par candidat.

Le modèle CLASSE, il ne décide pas de ce qui est proposable : la compatibilité et le stock sont vérifiés avant (voir recommendation_service).
Le score n'est pas une probabilité d'achat.
"""
from __future__ import annotations

import copy
import json
from functools import lru_cache
from pathlib import Path

MODEL_PATH = Path(__file__).resolve().parent.parent / "resources" / "basket_model.json"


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

    def with_new_products(self, products: dict[int, tuple[str, set[str]]]) -> tuple[BasketModel, set[int]]:
        """Copie du modèle complétée pour les produits ajoutés APRÈS l'entraînement : moyenne des pièces connues de même catégorie partageant un
        équipement (à défaut, partageant un équipement). `products` : identifiant -> (catégorie, modèles d'équipement). Renvoie aussi les
        identifiants estimés. Sans aucune pièce connue pour le même équipement, le produit reste inconnu : on ne devine pas."""
        known = [(pid, products[pid]) for pid in self.index if pid in products]
        out = copy.copy(self)
        out.index, out.inside, out.outside, out.log_popularity = dict(self.index), list(self.inside), list(self.outside), list(self.log_popularity)
        estimated: set[int] = set()
        for pid, (category, models) in products.items():
            if pid in self.index:
                continue
            shared = [(k, c) for k, (c, m) in known if m & models]
            peers = [self.index[k] for k, c in shared if c == category] or [self.index[k] for k, _ in shared]
            if not peers:
                continue
            out.index[pid] = len(out.inside)
            out.inside.append([sum(col) / len(peers) for col in zip(*(self.inside[n] for n in peers))])
            out.outside.append([sum(col) / len(peers) for col in zip(*(self.outside[n] for n in peers))])
            out.log_popularity.append(sum(self.log_popularity[n] for n in peers) / len(peers))
            estimated.add(pid)
        return out, estimated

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

"""Paniers d'achat SIMULÉS pour entraîner le modèle « souvent acheté avec » : la démonstration n'a que 70 commandes, beaucoup trop peu.

Ce ne sont PAS des achats réels. Le simulateur décide lui-même quelles pièces vont ensemble (hypothèses ci-dessous) : le modèle ne peut apprendre
que ces habitudes inventées. Ses scores ne disent rien du comportement de vrais clients.

Hypothèses : un atelier possède 1 à 3 modèles d'équipement ; un panier concerne UNE intervention sur l'un d'eux ; il part d'une pièce principale
puis ajoute des pièces compatibles avec le même modèle, selon des affinités entre catégories ; 8 % des lignes sont du bruit (pièce au hasard).
"""
from __future__ import annotations

import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "data" / "database" / "seeds"))
import dataset  # noqa: E402  (catalogue de démonstration du dépôt)

NOISE = 0.08
# Après la pièce principale (clé), probabilité relative d'ajouter une pièce de chaque catégorie.
AFFINITY = {
    "pump": {"accessory": 5, "sensor": 3, "motor": 1},
    "motor": {"electronic_board": 4, "accessory": 3, "pump": 1},
    "electronic_board": {"sensor": 5, "accessory": 2, "motor": 1},
    "sensor": {"electronic_board": 4, "accessory": 2, "pump": 1},
    "accessory": {"pump": 3, "sensor": 2, "motor": 1},
}


def catalogue() -> list[dict]:
    return dataset.build_products() + dataset.build_extra_sector_products()


def simulate(count: int = 4000, seed: int = 20261208, workshops: int = 300, source: list[dict] | None = None) -> list[list[int]]:
    """`count` paniers (listes d'identifiants de produits sans doublon), dans l'ordre chronologique. Déterministe pour une graine donnée."""
    rng = random.Random(seed)
    products = [p for p in (source or catalogue()) if p["status"].lower() == "active" and p["compatibility"]]   # `source` : catalogue réel (réentraînement)
    by_model: dict[str, list[dict]] = {}
    for p in products:
        for c in p["compatibility"]:
            by_model.setdefault(c["equipment_model"], []).append(p)
    models = sorted(by_model)
    # popularité inégale des références (quelques-unes se vendent beaucoup plus), propre à la graine
    weight = {p["product_id"]: 1.0 / (rank + 1) ** 0.6 for rank, p in enumerate(rng.sample(products, len(products)))}
    owned = [rng.sample(models, rng.choice((1, 1, 2, 3))) for _ in range(workshops)]

    def pick(pool: list[dict]) -> int:
        return rng.choices([p["product_id"] for p in pool], [weight[p["product_id"]] for p in pool])[0]

    baskets: list[list[int]] = []
    while len(baskets) < count:
        model = rng.choice(owned[rng.randrange(workshops)])
        pool = by_model[model]
        main_id = pick(pool)
        main = next(p for p in pool if p["product_id"] == main_id)
        basket = [main["product_id"]]
        for _ in range(rng.choices((0, 1, 2, 3), (25, 40, 25, 10))[0]):
            if rng.random() < NOISE:
                extra = rng.choice(products)["product_id"]
            else:
                wanted = AFFINITY[main["category"].lower()]
                candidates = [p for p in pool if p["category"].lower() in wanted]
                if not candidates:
                    continue
                extra = rng.choices([p["product_id"] for p in candidates], [wanted[p["category"].lower()] * weight[p["product_id"]] for p in candidates])[0]
            if extra not in basket:
                basket.append(extra)
        baskets.append(basket)
    return baskets

#!/usr/bin/env python3
"""Publie les remises « acheté avec » choisies par le modèle de recommandation.

Pour chaque produit publié, le modèle classe les produits compatibles et moins chers ; les mieux classés reçoivent une remise.
La publication remplace la précédente. La remise est ensuite appliquée par orders-service, jamais par l'interface.

    python scripts/publish_offers.py                           # 2 offres par produit, 10 %
    python scripts/publish_offers.py --discount 15 --per-product 3
    python scripts/publish_offers.py --clear                   # retire toutes les remises

Exige la pile démarrée. Connexion administrateur de démonstration (le mot de passe est lu par le script, jamais affiché).
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests" / "integration" / "auth"))
sys.path.insert(0, str(ROOT / "Backend" / "services" / "repairs-service" / "app" / "services"))
import basket_model  # noqa: E402  (même code et même modèle que repairs-service)
import kc  # noqa: E402  (aide de test : connexion Keycloak réelle)

GATEWAY = "http://127.0.0.1:18081"
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
QUERY = """query($p: Int!){ products(filter:{lifecycle: PUBLISHED, status: ACTIVE}, sort: NAME_ASC, page:$p, pageSize:100){
  total items{ productId category priceCents compatibility{ equipmentModel } } } }"""


def choose(products: list[dict], model: basket_model.BasketModel, per_product: int, discount: int) -> list[dict]:
    """Paires publiables : modèle d'équipement commun, produit remisé moins cher (à prix égal, identifiant plus grand : règle d'orders-service)."""
    models = {p["productId"]: {c["equipmentModel"].strip().casefold() for c in p["compatibility"]} for p in products}
    price = {p["productId"]: p["priceCents"] for p in products}
    model, _ = model.with_new_products({p["productId"]: (p["category"], models[p["productId"]]) for p in products})   # produits ajoutés après l'entraînement
    offers = []
    for trigger in sorted(price):
        candidates = [pid for pid in price if pid != trigger and models[pid] & models[trigger]
                      and (price[trigger] > price[pid] or (price[trigger] == price[pid] and trigger < pid))]
        scores = model.scores([trigger], candidates)
        for pid in sorted(scores, key=lambda i: (-scores[i], i))[:per_product]:
            offers.append({"trigger_product_id": trigger, "offered_product_id": pid, "discount_percent": discount, "score": round(scores[pid], 4)})
    return offers


def catalogue(http: httpx.Client) -> list[dict]:
    out: list[dict] = []
    page = 1
    while True:
        r = http.post("/v1/catalog/graphql", json={"query": QUERY, "variables": {"p": page}})
        r.raise_for_status()
        data = r.json()["data"]["products"]
        out += data["items"]
        if len(out) >= data["total"] or not data["items"]:
            return out
        page += 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--discount", type=int, default=10, choices=range(1, 31), metavar="1..30", help="remise en %%")
    ap.add_argument("--per-product", type=int, default=2, choices=range(1, 6), metavar="1..5")
    ap.add_argument("--clear", action="store_true", help="retirer toutes les remises")
    args = ap.parse_args()

    token = kc.login("reloop-admin-web", "admin.demo", kc.seed_password()).access_token
    model = basket_model.load_model()
    with httpx.Client(base_url=GATEWAY, headers={"Authorization": f"Bearer {token}"}, timeout=60) as http:
        offers = [] if args.clear else choose(catalogue(http), model, args.per_product, args.discount)
        if not offers and not args.clear:
            print("aucune paire publiable : rien n'a été modifié")
            return 1
        r = http.put("/v1/offers", json={"model_version": model.version, "items": offers})
        if r.status_code != 200:
            print(f"publication refusée : {r.status_code} {r.text[:300]}")
            return 1
    print(f"{r.json()['published']} offres publiées ({'retrait' if args.clear else f'{args.discount} %'}), modèle {model.version}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

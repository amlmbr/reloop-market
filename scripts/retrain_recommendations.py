#!/usr/bin/env python3
"""Réentraîne « souvent acheté avec » sur le catalogue et les commandes de la boutique, puis le met en service.

1. lit le catalogue publié (les produits ajoutés depuis le dernier entraînement en font partie) et les commandes payées ;
2. entraîne sur ces commandes réelles, complétées par des paniers SIMULÉS à partir du même catalogue (les commandes seules sont trop peu nombreuses) ;
3. écrit le modèle, reconstruit repairs-service et republie les remises.

    python scripts/retrain_recommendations.py                 # tout
    python scripts/retrain_recommendations.py --no-deploy     # entraîner seulement (le service garde l'ancien modèle)

Exige la pile démarrée et numpy (.venv). Connexion administrateur de démonstration (mot de passe lu par le script, jamais affiché).
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
ML = ROOT / "Backend" / "services" / "repairs-service" / "ml"
sys.path.insert(0, str(ROOT / "tests" / "integration" / "auth"))
sys.path.insert(0, str(ML))
import kc  # noqa: E402  (aide de test : connexion Keycloak réelle)
from simulate_baskets import simulate  # noqa: E402

GATEWAY = "http://127.0.0.1:18081"
PAID = {"PAID", "PREPARING", "SHIPPED", "DELIVERED"}
QUERY = """query($p: Int!){ products(filter:{lifecycle: PUBLISHED, status: ACTIVE}, sort: NAME_ASC, page:$p, pageSize:100){
  total items{ productId sku category compatibility{ equipmentModel } } } }"""
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def pages(fetch) -> list[dict]:
    out: list[dict] = []
    page = 1
    while True:
        data = fetch(page)
        out += data["items"]
        if len(out) >= data["total"] or not data["items"]:
            return out
        page += 1


def catalogue(http: httpx.Client) -> list[dict]:
    """Catalogue réel au format du simulateur. Les produits des tests automatiques (RL-TST-*) sont écartés."""
    def fetch(page):
        r = http.post("/v1/catalog/graphql", json={"query": QUERY, "variables": {"p": page}})
        r.raise_for_status()
        return r.json()["data"]["products"]
    return [{"product_id": p["productId"], "category": p["category"], "status": "active",
             "compatibility": [{"equipment_model": c["equipmentModel"]} for c in p["compatibility"]]}
            for p in pages(fetch) if not p["sku"].startswith("RL-TST")]


def paid_baskets(http: httpx.Client, products: set[int]) -> list[list[int]]:
    """Commandes payées d'au moins deux produits du catalogue, de la plus ancienne à la plus récente."""
    def fetch(page):
        r = http.get("/v1/orders", params={"page": page, "page_size": 100, "sort": "created_asc"})
        r.raise_for_status()
        return r.json()
    baskets = []
    for order in pages(fetch):
        if order["status"] not in PAID:
            continue
        r = http.get(f"/v1/orders/{order['id']}")
        r.raise_for_status()
        items = [i["product_id"] for i in r.json()["items"] if i["product_id"] in products]
        if len(items) >= 2:
            baskets.append(items)
    return baskets


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--count", type=int, default=4000, help="nombre de paniers simulés")
    ap.add_argument("--seed", type=int, default=20261208)
    ap.add_argument("--no-deploy", action="store_true", help="ne pas reconstruire repairs-service ni republier les remises")
    ap.add_argument("--out", type=Path, help="écrire le modèle ailleurs (essai : implique --no-deploy)")
    args = ap.parse_args()

    token = kc.login("reloop-admin-web", "admin.demo", kc.seed_password()).access_token
    with httpx.Client(base_url=GATEWAY, headers={"Authorization": f"Bearer {token}"}, timeout=60) as http:
        products = catalogue(http)
        real = paid_baskets(http, {p["product_id"] for p in products})
    simulated = simulate(args.count, args.seed, source=products)
    source = f"{len(real)} paniers de commandes de la boutique + {len(simulated)} paniers SIMULÉS sur le catalogue réel"
    print(f"catalogue : {len(products)} produits ; {source}")
    with tempfile.TemporaryDirectory() as tmp:
        baskets = Path(tmp) / "paniers.json"
        baskets.write_text(json.dumps(real + simulated), encoding="utf-8")       # les commandes réelles tombent dans la part d'apprentissage
        subprocess.run([sys.executable, str(ML / "train_basket_model.py"), "--baskets", str(baskets), "--seed", str(args.seed), "--source", source,
                        *(["--out", str(args.out)] if args.out else [])], check=True)
    if args.no_deploy or args.out:
        return 0
    subprocess.run(["docker", "compose", "--profile", "core", "up", "-d", "--build", "--wait", "repairs-service"], cwd=ROOT, check=True)
    return subprocess.run([sys.executable, str(ROOT / "scripts" / "publish_offers.py")], cwd=ROOT).returncode


if __name__ == "__main__":
    sys.exit(main())

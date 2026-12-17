"""Réensemencement du jeu de démonstration (pile réelle) : les saisies et les images choisies au back-office sont conservées, les anciennes valeurs générées sont actualisées.

Quatre références de démonstration sont modifiées puis RÉTABLIES à l'identique ; le test est ignoré si l'une d'elles a été modifiée localement."""
import sys
from pathlib import Path

import pytest

from test_image_library import attach, shown
from test_nginx_gateway import gw
from test_recette_via_nginx import gql

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / "Backend" / "data" / "database" / "seeds"), str(ROOT / "Backend" / "data" / "database")]

import seed  # noqa: E402
from common import mongo_client  # noqa: E402
from dataset import PREVIOUS_GENERATED, build_world  # noqa: E402

EDITED, PHOTO_ONLY, REMOVED, STALE = "RL-BRD-0001", "RL-SNS-0001", "RL-BRD-0002", "RL-PMP-0001"
UPDATE = "mutation($id:Int!,$i:UpdateProductInput!){ updateProduct(productId:$id, input:$i){ version } }"


def test_reseeding_keeps_manual_changes_and_refreshes_former_generated_values(tokens):
    world = build_world()
    wanted = {p["sku"]: p for p in world.products}
    client = mongo_client("catalog_owner")
    catalog = client["reloop_catalog"].catalog
    before = {sku: catalog.find_one({"sku": sku}) for sku in (EDITED, PHOTO_ONLY, REMOVED, STALE)}
    for sku, doc in before.items():
        if doc.get("images_curated") or doc["version"] != wanted[sku]["version"]:
            pytest.skip(f"référence de démonstration modifiée localement : {sku}")
    typed = {"manufacturer_reference": "MR-SAISIE", "connectors": ["J9"], "revision": "Z"}
    try:
        # 1. caractéristiques, description et image saisies au back-office
        r = gql(tokens["catalog_manager"], UPDATE, {"id": before[EDITED]["product_id"], "i": {"attributes": typed, "description": "Saisie manuelle", "expectedVersion": before[EDITED]["version"]}})
        assert "errors" not in r.json(), r.text
        assert attach(tokens["catalog_manager"], before[EDITED]["product_id"], "RL-PH-05", replace=True).status_code in (200, 201)
        # 2. seule la photo est changée, sur une fiche qui porte encore les anciennes valeurs générées
        for sku in (PHOTO_ONLY, STALE):
            catalog.update_one({"sku": sku}, {"$set": PREVIOUS_GENERATED[sku]})
        assert attach(tokens["catalog_manager"], before[PHOTO_ONLY]["product_id"], "RL-PH-05", replace=True).status_code in (200, 201)
        # 3. photo retirée
        asset = before[REMOVED]["images"][0]["asset_id"]
        assert gw(tokens["admin"], "DELETE", f"/v1/catalog/products/{before[REMOVED]['product_id']}/images/{asset}").status_code in (200, 204)

        seed.seed_mongo(world)

        after = {sku: catalog.find_one({"sku": sku}) for sku in before}
        assert after[EDITED]["attributes"] == typed and after[EDITED]["description"] == "Saisie manuelle"
        assert [i["asset_id"] for i in after[EDITED]["images"]] == ["RL-PH-05"]
        assert [i["assetId"] for i in shown(tokens, EDITED)] == ["RL-PH-05"]
        assert [i["asset_id"] for i in after[PHOTO_ONLY]["images"]] == ["RL-PH-05"], "l'image choisie est conservée"
        assert after[PHOTO_ONLY]["attributes"] == wanted[PHOTO_ONLY]["attributes"], "les anciennes valeurs générées sont actualisées malgré le changement de photo"
        assert after[REMOVED]["images"] == [], "une photo retirée n'est pas réintroduite"
        for field in ("attributes", "description", "tags"):
            assert after[STALE][field] == wanted[STALE][field], field
        # inconnu = absent de valeur, jamais zéro
        read = gql(tokens["customer"], "query($q:String!){ products(filter:{search:$q}){ items { attributes } } }", {"q": STALE}).json()["data"]["products"]["items"][0]["attributes"]
        assert read == {"voltage": None, "flow_rate": None, "pressure": None, "dimensions": None}
    finally:
        for doc in before.values():
            catalog.replace_one({"_id": doc["_id"]}, doc)
        client.close()

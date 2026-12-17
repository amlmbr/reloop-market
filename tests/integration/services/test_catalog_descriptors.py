"""Descripteurs commerciaux du catalogue (secteur, famille d'équipement, marque, référence fabricant), filtres, tri par référence et recherche par
référence : le même modèle décrit plusieurs secteurs. Appels PUBLICS via NGINX ; données `RL-TST-DSC-*` propres à l'exécution."""
import uuid

import pytest

from test_recette_via_nginx import PUMP, gql
from test_nginx_gateway import gw  # noqa: F401  (réexporté pour les fixtures)
from run_guard import new_sku  # noqa: E402  (SKU marqué par l'identité de l'exécution : voir tests/run_guard.py)

FIELDS = "productId sku name sector equipmentFamily brand manufacturerRef version lifecycle status"
CREATE = "mutation($i: CreateProductInput!){ createProduct(input:$i){ %s } }" % FIELDS


def make(tokens, **over):
    sku = over.pop("sku", new_sku("DSC"))
    inp = {"sku": sku, "name": "Servomoteur de gouverne de test", "category": "PUMP", "priceCents": 45000, "attributes": PUMP, "publish": True,
           "sector": "AERONAUTICS", "equipmentFamily": "Aviation légère de test", "brand": "Aerolis-test", "manufacturerRef": "FAB-" + uuid.uuid4().hex[:6].upper(), **over}
    d = gql(tokens["catalog_manager"], CREATE, {"i": inp}).json()
    assert "errors" not in d, d
    return d["data"]["createProduct"]


def test_descriptors_are_stored_filtered_sorted_and_searchable_by_reference(tokens):
    p = make(tokens)
    assert (p["sector"], p["equipmentFamily"], p["brand"]) == ("AERONAUTICS", "Aviation légère de test", "Aerolis-test") and p["manufacturerRef"].startswith("FAB-")
    # filtre par secteur : la référence neuve est trouvée, une référence industrielle n'y figure pas
    page = gql(tokens["customer"], "query($q:String!){ products(filter:{sector: AERONAUTICS, search:$q}, pageSize: 20){ total items { sku sector } } }", {"q": p["sku"]}).json()["data"]["products"]
    assert [i["sku"] for i in page["items"]] == [p["sku"]]
    other = gql(tokens["customer"], "query($q:String!){ products(filter:{sector: AUTOMOTIVE, search:$q}){ total } }", {"q": p["sku"]}).json()["data"]["products"]
    assert other["total"] == 0
    # recherche par référence : SKU (préfixe, sans casse) et référence fabricant
    by_sku = gql(tokens["catalog_manager"], "query($q:String!){ products(filter:{search:$q}){ items { sku } } }", {"q": p["sku"][:-3].lower()}).json()["data"]["products"]["items"]
    assert p["sku"] in [i["sku"] for i in by_sku]
    by_ref = gql(tokens["catalog_manager"], "query($q:String!){ products(filter:{search:$q}){ items { sku manufacturerRef } } }", {"q": p["manufacturerRef"]}).json()["data"]["products"]["items"]
    assert [i["sku"] for i in by_ref] == [p["sku"]]
    # le jeu historique et les deux nouveaux secteurs existent (secteur renseigné pour toutes les références amorcées)
    totals = {s: gql(tokens["analyst"], "{ products(filter:{sector: %s}, pageSize:1){ total } }" % s).json()["data"]["products"]["total"] for s in ("AUTOMOTIVE", "AERONAUTICS", "INDUSTRIAL")}
    assert totals["AUTOMOTIVE"] >= 10 and totals["AERONAUTICS"] >= 10 and totals["INDUSTRIAL"] >= 30, totals
    # tri par référence : ordre croissant, stable entre deux pages
    items = gql(tokens["analyst"], "{ products(filter:{sector: AUTOMOTIVE}, sort: SKU_ASC, pageSize: 100){ items { sku } } }").json()["data"]["products"]["items"]
    skus = [i["sku"] for i in items]
    assert skus == sorted(skus) and len(skus) >= 10


def test_an_exact_reference_is_not_drowned_by_products_sharing_one_of_its_words(tokens):
    """Constaté : la recherche d'une référence RL-TST-…-DSC-… renvoyait tous les produits contenant un de ses mots, triés par nom ; la référence cherchée n'était pas sur la première page."""
    target = make(tokens, name="Zzz servomoteur dernier par le nom")
    for _ in range(9):
        make(tokens, name="Aaa pompe DSC premiere par le nom")
    q = "query($q:String!){ products(filter:{search:$q}, sort: NAME_ASC, pageSize: 8){ total items { sku } } }"
    exact = gql(tokens["customer"], q, {"q": target["sku"]}).json()["data"]["products"]
    assert [i["sku"] for i in exact["items"]] == [target["sku"]] and exact["total"] == 1
    unknown = gql(tokens["customer"], q, {"q": new_sku("DSC")}).json()["data"]["products"]                # référence inconnue : rien, pas les produits qui partagent un mot
    assert unknown["total"] == 0 and unknown["items"] == []
    by_word = gql(tokens["customer"], q, {"q": "servomoteur"}).json()["data"]["products"]                  # la recherche par nom reste une recherche plein texte
    assert by_word["total"] >= 1 and by_word["items"]


def test_descriptors_validation_update_and_rights(tokens):
    bad = gql(tokens["catalog_manager"], CREATE, {"i": {"sku": new_sku("DSC"), "name": "x", "category": "PUMP", "priceCents": 10, "attributes": PUMP, "brand": "m" * 200}}).json()
    assert bad["errors"][0]["extensions"]["code"] == "VALIDATION_ERROR"
    unknown = gql(tokens["catalog_manager"], CREATE, {"i": {"sku": "RL-TST-DSC-BAD00001", "name": "x", "category": "PUMP", "priceCents": 10, "attributes": PUMP, "sector": "SPACE"}}).json()
    assert "errors" in unknown, "un secteur absent du référentiel est refusé"
    sku = new_sku("DSC")
    refused = gql(tokens["catalog_manager"], CREATE, {"i": {"sku": sku, "name": "x", "category": "TOASTER", "priceCents": 10, "attributes": {}}}).json()
    assert refused["errors"][0]["extensions"]["code"] == "VALIDATION_ERROR", "une catégorie absente du référentiel est refusée par le service"
    assert gql(tokens["catalog_manager"], "query($q:String!){ products(filter:{search:$q}){ total } }", {"q": sku}).json()["data"]["products"]["total"] == 0
    p = make(tokens, publish=False)
    up = gql(tokens["catalog_manager"], "mutation($id:Int!,$i:UpdateProductInput!){ updateProduct(productId:$id, input:$i){ %s } }" % FIELDS,
             {"id": p["productId"], "i": {"brand": "Marque modifiée", "sector": "INDUSTRIAL", "expectedVersion": p["version"]}}).json()["data"]["updateProduct"]
    assert up["brand"] == "Marque modifiée" and up["sector"] == "INDUSTRIAL" and up["version"] == p["version"] + 1 and up["equipmentFamily"] == p["equipmentFamily"], "champs non modifiés conservés"
    # un client ne voit pas un brouillon, même en filtrant sur son secteur
    hidden = gql(tokens["customer"], "query($q:String!){ products(filter:{search:$q}){ total } }", {"q": p["sku"]}).json()["data"]["products"]["total"]
    assert hidden == 0
    # droits : un client ne peut pas poser ces champs
    d = gql(tokens["customer"], "mutation($id:Int!,$i:UpdateProductInput!){ updateProduct(productId:$id, input:$i){ productId } }",
            {"id": p["productId"], "i": {"brand": "pirate", "expectedVersion": up["version"]}}).json()
    assert d["errors"][0]["extensions"]["code"] == "FORBIDDEN"

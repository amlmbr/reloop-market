"""Bibliothèque d'images et référentiels sur la vraie pile (catalogue, MongoDB, MinIO, passerelle) : import sans doublon (répété et simultané), réutilisation sur un autre produit,
retrait qui ne supprime pas l'image partagée, filtres, pagination, droits côté serveur, secteur ajouté sans redéploiement. Les images et les secteurs de test sont retirés."""
import concurrent.futures
import io
import random
import uuid

import httpx
import pytest
from PIL import Image

from common import mongo_client  # noqa: E402  (chargé par conftest)
from test_catalog_descriptors import make
from test_nginx_gateway import GATEWAY, gw
from test_recette_via_nginx import gql

LIBRARY = f"{GATEWAY}/v1/catalog/library"
PRODUCTS = f"{GATEWAY}/v1/catalog/products"
IMAGES = "query($q:String!){ products(filter:{search:$q}){ items { images { path assetId representation credit license } } } }"


def auth(token):
    return {"Authorization": f"Bearer {token}"}


def unique_jpeg() -> bytes:
    """Une image différente à chaque appel : la déduplication ne doit pas rencontrer celle d'une autre exécution."""
    out = io.BytesIO()
    Image.frombytes("RGB", (32, 32), random.randbytes(32 * 32 * 3)).save(out, "JPEG")
    return out.getvalue()


def import_image(token, content, **meta):
    data = {"title": "Image d'essai TST", "alt": "Image d'essai", "representation": "family", "license": "CC0", "credit": "Essai automatique", "rights_declared": "true",
            "sectors": "AGRICULTURE", "categories": "PUMP", **meta}
    return httpx.post(LIBRARY, headers=auth(token) if token else {}, data=data, files={"file": ("p.jpg", content, "image/jpeg")}, timeout=60)


def attach(token, product_id, image_id, **more):
    return httpx.post(f"{PRODUCTS}/{product_id}/images/library", headers=auth(token) if token else {}, json={"image_id": image_id, **more}, timeout=60)


def shown(tokens, sku):
    return gql(tokens["catalog_manager"], IMAGES, {"q": sku}).json()["data"]["products"]["items"][0]["images"]


@pytest.fixture()
def made(tokens):
    created: list[str] = []
    products: list[int] = []
    yield created, products
    for image_id in created:
        for product_id in products:
            gw(tokens["admin"], "DELETE", f"/v1/catalog/products/{product_id}/images/{image_id}")
        gw(tokens["admin"], "DELETE", f"/v1/catalog/library/{image_id}")


def new_product(tokens, made, **over):
    p = make(tokens, **over)
    made[1].append(p["productId"])
    return p


def test_the_same_image_imported_twice_exists_once(tokens, made):
    content = unique_jpeg()
    first, second = import_image(tokens["catalog_manager"], content), import_image(tokens["catalog_manager"], content, title="Autre titre")
    assert (first.status_code, second.status_code) == (201, 200), (first.text, second.text)
    assert first.json()["id"] == second.json()["id"] and second.json()["title"] == "Image d'essai TST"          # l'existante garde ses métadonnées
    made[0].append(first.json()["id"])


def test_the_same_image_imported_at_once_exists_once(tokens, made):
    content = unique_jpeg()
    with concurrent.futures.ThreadPoolExecutor(8) as pool:
        answers = list(pool.map(lambda _: import_image(tokens["catalog_manager"], content), range(8)))
    ids = {a.json()["id"] for a in answers}
    assert {a.status_code for a in answers} <= {200, 201} and len(ids) == 1, [a.status_code for a in answers]
    made[0].extend(ids)
    assert mongo_client("catalog_owner")["reloop_catalog"].media.count_documents({"_id": {"$in": list(ids)}}) == 1


def test_an_image_is_reused_on_two_products_and_removing_it_from_one_keeps_it(tokens, made):
    image = import_image(tokens["catalog_manager"], unique_jpeg()).json()
    made[0].append(image["id"])
    a, b = new_product(tokens, made), new_product(tokens, made)
    assert attach(tokens["catalog_manager"], a["productId"], image["id"]).status_code == 201
    again = attach(tokens["catalog_manager"], a["productId"], image["id"])
    assert again.status_code == 200 and len(shown(tokens, a["sku"])) == 1                                     # association rejouée : une seule
    assert attach(tokens["catalog_manager"], b["productId"], image["id"]).json()["usedBy"] == sorted([a["productId"], b["productId"]])
    assert gw(tokens["catalog_manager"], "DELETE", f"/v1/catalog/library/{image['id']}").status_code == 409      # affichée : pas supprimable
    assert gw(tokens["catalog_manager"], "DELETE", f"/v1/catalog/products/{a['productId']}/images/{image['id']}").status_code == 204
    assert shown(tokens, a["sku"]) == [] and shown(tokens, b["sku"])[0]["path"] == image["path"]
    assert httpx.get(GATEWAY + image["path"], timeout=30).status_code == 200


def test_attaching_the_same_image_at_once_associates_it_once(tokens, made):
    image = import_image(tokens["catalog_manager"], unique_jpeg()).json()
    made[0].append(image["id"])
    p = new_product(tokens, made)
    with concurrent.futures.ThreadPoolExecutor(6) as pool:
        codes = list(pool.map(lambda _: attach(tokens["catalog_manager"], p["productId"], image["id"]).status_code, range(6)))
    assert set(codes) <= {200, 201} and codes.count(201) >= 1 and len(shown(tokens, p["sku"])) == 1, codes


def test_replacing_the_association_shows_the_new_image_only(tokens, made):
    first, second = (import_image(tokens["catalog_manager"], unique_jpeg()).json() for _ in range(2))
    made[0].extend([first["id"], second["id"]])
    p = new_product(tokens, made)
    attach(tokens["catalog_manager"], p["productId"], first["id"])
    assert attach(tokens["catalog_manager"], p["productId"], second["id"], replace=True).status_code == 201
    assert [i["path"] for i in shown(tokens, p["sku"])] == [second["path"]] and httpx.get(GATEWAY + first["path"], timeout=30).status_code == 200


def test_filters_pagination_and_rights(tokens, made):
    marker = f"TST-{uuid.uuid4().hex[:8]}"
    a = import_image(tokens["catalog_manager"], unique_jpeg(), manufacturer=marker, sectors="AGRICULTURE", categories="PUMP").json()
    b = import_image(tokens["catalog_manager"], unique_jpeg(), manufacturer=marker, sectors="CONSTRUCTION", categories="SENSOR", representation="model", model="M-1").json()
    made[0].extend([a["id"], b["id"]])

    def browse(**params):
        return httpx.get(LIBRARY, headers=auth(tokens["admin"]), params={"manufacturer": marker, **params}, timeout=30).json()

    assert browse()["total"] == 2 and marker in browse()["facets"]["manufacturers"]
    assert [i["id"] for i in browse(sector="CONSTRUCTION")["items"]] == [b["id"]] and [i["id"] for i in browse(category="PUMP")["items"]] == [a["id"]]
    assert [i["id"] for i in browse(representation="model", model="M-1")["items"]] == [b["id"]]
    assert browse(page=2, page_size=1)["total"] == 2 and len(browse(page=2, page_size=1)["items"]) == 1
    for who, status in (("customer", 403), ("sales", 403), ("analyst", 403), (None, 401)):
        token = tokens[who] if who else None
        assert httpx.get(LIBRARY, headers=auth(token) if token else {}, timeout=30).status_code == status, who
        assert import_image(token, unique_jpeg()).status_code == status, who
    assert import_image(tokens["catalog_manager"], unique_jpeg(), rights_declared="").status_code == 422


def test_a_sector_added_without_redeploying_is_usable_on_a_product_and_an_image(tokens, made):
    code = f"tst_{uuid.uuid4().hex[:8]}"
    body = {"code": code, "label": "Secteur d'essai"}
    url = f"{GATEWAY}/v1/catalog/referentials/sector"
    try:
        assert httpx.post(url, headers=auth(tokens["catalog_manager"]), json=body, timeout=30).status_code == 403
        assert httpx.post(url, headers=auth(tokens["admin"]), json=body, timeout=30).status_code == 201
        assert httpx.post(url, headers=auth(tokens["admin"]), json=body, timeout=30).status_code == 409          # envoyé deux fois : une seule entrée
        p = new_product(tokens, made, sector=code.upper())
        assert p["sector"] == code.upper()
        image = import_image(tokens["catalog_manager"], unique_jpeg(), sectors=code.upper())
        assert image.status_code == 201
        made[0].append(image.json()["id"])
        listed = httpx.get(f"{GATEWAY}/v1/catalog/referentials", headers=auth(tokens["customer"]), timeout=30).json()["sectors"]
        assert next(s for s in listed if s["code"] == code.upper())["productCount"] == 1
    finally:
        mongo_client("catalog_owner")["reloop_catalog"].referentials.delete_many({"_id": f"sector:{code}"})


def test_the_same_sector_added_at_once_creates_one(tokens):
    code = f"tst_{uuid.uuid4().hex[:8]}"
    try:
        with concurrent.futures.ThreadPoolExecutor(6) as pool:
            codes = list(pool.map(lambda _: httpx.post(f"{GATEWAY}/v1/catalog/referentials/sector", headers=auth(tokens["admin"]), json={"code": code, "label": "Essai"}, timeout=30).status_code, range(6)))
        assert codes.count(201) == 1 and set(codes) == {201, 409}, codes
    finally:
        mongo_client("catalog_owner")["reloop_catalog"].referentials.delete_many({"_id": f"sector:{code}"})

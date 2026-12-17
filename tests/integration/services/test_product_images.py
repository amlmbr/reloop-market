"""Photographies de produits (ADR-038) sur la vraie pile : catalogue, MinIO (compartiment `product-images`), passerelle NGINX.

Prérequis : profils core ET data (MinIO). Chaque test retire les photographies qu'il a créées (le nettoyage des produits ne supprime pas les fichiers de MinIO).
Preuves : envoi par la passerelle, lecture PUBLIQUE sans jeton, provenance, idempotence (répétée et simultanée), rôles, fichiers refusés, tailles, retrait, et
ISOLATION entre le compartiment des images et les zones du data lake (comptes MinIO distincts, droits distincts)."""
import concurrent.futures
import io
import random
import uuid
from pathlib import Path

import httpx
import pytest
from minio import Minio
from minio.error import S3Error
from PIL import Image

from test_catalog_descriptors import make
from test_nginx_gateway import GATEWAY, gw
from test_recette_via_nginx import gql

ROOT = Path(__file__).resolve().parents[3]
FORM = {"representation": "model", "alt": "Vanne papillon en acier, vue de face", "credit": "ReLoop Market (photo de test)", "license": "Photo propre", "source": ""}
LIST = "query($q:String!){ products(filter:{search:$q}){ items { productId images { path alt source license credit isPlaceholder assetId representation width height } } } }"


def jpeg(color=(30, 120, 80), size=(640, 480)) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", size, color).save(out, "JPEG")
    return out.getvalue()


def noisy_png(size=(1500, 1100)) -> bytes:
    """Une image qui ne se compresse pas : plusieurs Mo, pour éprouver la limite de taille de la passerelle."""
    rnd = random.Random(7)
    img = Image.frombytes("RGB", size, rnd.randbytes(size[0] * size[1] * 3))
    out = io.BytesIO()
    img.save(out, "PNG", compress_level=0)
    return out.getvalue()


def upload(token, product_id, data, form=None, name="photo.jpg", mime="image/jpeg"):
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    return httpx.post(f"{GATEWAY}/v1/catalog/products/{product_id}/images", headers=headers, data=FORM if form is None else form, files={"file": (name, data, mime)}, timeout=60)


def images_of(tokens, sku):
    return gql(tokens["catalog_manager"], LIST, {"q": sku}).json()["data"]["products"]["items"][0]["images"]


@pytest.fixture()
def product(tokens):
    p = make(tokens)
    made: list[str] = []
    yield p, made
    left = [i["path"].rsplit("/", 1)[-1].split(".")[0] for i in images_of(tokens, p["sku"]) if i["path"].startswith("/v1/catalog/images/")]   # y compris les envois simultanés
    for image_id in dict.fromkeys(made + left):                            # détache puis retire de la bibliothèque : les produits de test sont purgés par la fixture du module, pas les images
        gw(tokens["admin"], "DELETE", f"/v1/catalog/products/{p['productId']}/images/{image_id}")
        gw(tokens["admin"], "DELETE", f"/v1/catalog/library/{image_id}")


def sent(product, response):
    assert response.status_code in (200, 201), response.text
    product[1].append(response.json()["id"])
    return response.json()


def test_a_photo_sent_through_the_gateway_is_readable_without_a_token_and_listed_with_its_provenance(tokens, product):
    p, _ = product
    body = sent(product, upload(tokens["catalog_manager"], p["productId"], jpeg()))
    assert body["path"] == f"/v1/catalog/images/{body['id']}.jpg" and (body["width"], body["height"]) == (640, 480) and body["isPlaceholder"] is False
    public = httpx.get(GATEWAY + body["path"], timeout=30)                   # AUCUN jeton : une balise <img> n'en envoie pas
    assert public.status_code == 200 and public.headers["content-type"] == "image/jpeg" and "immutable" in public.headers["cache-control"]
    assert public.headers["x-content-type-options"] == "nosniff" and Image.open(io.BytesIO(public.content)).size == (640, 480)
    listed = images_of(tokens, p["sku"])
    assert [i["path"] for i in listed] == [body["path"]]
    assert (listed[0]["representation"], listed[0]["credit"], listed[0]["license"], listed[0]["alt"]) == ("model", FORM["credit"], "Photo propre", FORM["alt"])
    assert httpx.head(GATEWAY + body["path"], timeout=30).status_code == 200


def test_the_same_photo_sent_twice_is_stored_once(tokens, product):
    p, _ = product
    first = upload(tokens["catalog_manager"], p["productId"], jpeg((200, 40, 40)))
    second = upload(tokens["catalog_manager"], p["productId"], jpeg((200, 40, 40)))
    assert first.status_code == 201 and second.status_code == 200 and second.headers.get("idempotent-replay") == "true"
    assert first.json()["id"] == second.json()["id"]
    product[1].append(first.json()["id"])
    assert len(images_of(tokens, p["sku"])) == 1, "un renvoi après une coupure réseau ne crée pas de doublon"
    assert upload(tokens["catalog_manager"], p["productId"], jpeg((40, 40, 200))).status_code == 201, "une photo différente, elle, s'ajoute"


def test_the_same_photo_sent_at_once_is_stored_once(tokens, product):
    p, _ = product
    data = jpeg((10, 160, 200))
    with concurrent.futures.ThreadPoolExecutor(6) as pool:
        results = list(pool.map(lambda _: upload(tokens["catalog_manager"], p["productId"], data), range(6)))
    assert {r.status_code for r in results} <= {200, 201}, [r.status_code for r in results]
    assert len({r.json()["id"] for r in results}) == 1
    product[1].append(results[0].json()["id"])
    assert len(images_of(tokens, p["sku"])) == 1


@pytest.mark.parametrize("who,status", [("sales", 403), ("analyst", 403), ("logistics", 403), ("customer", 403), (None, 401)])
def test_only_catalog_staff_may_send_or_remove_a_photo(tokens, product, who, status):
    p, _ = product
    token = tokens[who] if who else None
    assert upload(token, p["productId"], jpeg()).status_code == status
    assert gw(token, "DELETE", f"/v1/catalog/products/{p['productId']}/images/{'a' * 32}").status_code == status
    assert images_of(tokens, p["sku"]) == []


def test_files_that_are_not_images_are_refused_and_nothing_is_stored(tokens, product):
    p, _ = product
    t = tokens["catalog_manager"]
    gif = io.BytesIO()
    Image.new("RGB", (8, 8)).save(gif, "GIF")
    assert upload(t, p["productId"], b"<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>", name="x.svg", mime="image/svg+xml").status_code == 422
    assert upload(t, p["productId"], b"MZ\x90\x00" + b"\x00" * 300, name="photo.jpg").status_code == 422
    assert upload(t, p["productId"], gif.getvalue(), name="photo.jpg").status_code == 415
    assert upload(t, p["productId"], b"").status_code in (400, 422)
    assert images_of(tokens, p["sku"]) == []


def test_provenance_is_mandatory(tokens, product):
    p, _ = product
    t = tokens["catalog_manager"]
    for missing in ("alt", "credit", "license", "representation"):
        assert upload(t, p["productId"], jpeg(), form={k: v for k, v in FORM.items() if k != missing}).status_code == 422, missing
    assert upload(t, p["productId"], jpeg(), form={**FORM, "representation": "generated-by-ai"}).status_code == 422
    assert images_of(tokens, p["sku"]) == []


def test_the_gateway_takes_a_five_megabyte_photo_but_still_limits_every_other_route_and_larger_bodies(tokens, product):
    p, _ = product
    big = noisy_png()
    assert 3_000_000 < len(big) < 5_000_000, len(big)
    body = sent(product, upload(tokens["catalog_manager"], p["productId"], big, name="grande.png", mime="image/png"))
    assert max(body["width"], body["height"]) == 1500 or max(body["width"], body["height"]) <= 1600
    too_big = upload(tokens["catalog_manager"], p["productId"], b"\xff\xd8" + b"0" * 7_000_000)
    assert too_big.status_code == 413, "au-delà de 6 Mo, la passerelle refuse avant même d'atteindre le service"
    elsewhere = gw(tokens["catalog_manager"], "POST", "/v1/catalog/graphql", content=b"x" * 2_000_000, headers={"Content-Type": "application/json"})
    assert elsewhere.status_code == 413, "la limite de 1 Mo reste celle de toutes les autres routes"


def test_the_only_public_catalog_route_is_the_read_of_an_exact_image_identifier(tokens, product):
    p, _ = product
    body = sent(product, upload(tokens["catalog_manager"], p["productId"], jpeg()))
    assert httpx.get(f"{GATEWAY}/v1/catalog/images/{'0' * 32}.jpg", timeout=30).status_code == 404          # identifiant inconnu : 404, sans jeton
    for path in ("/v1/catalog/graphql", "/v1/catalog/images/not-an-id.jpg", f"/v1/catalog/images/{body['id']}.png", f"/v1/catalog/images/{body['id']}.jpg/../../graphql",
                 f"/v1/catalog/products/{p['productId']}/images"):
        assert httpx.get(GATEWAY + path, timeout=30).status_code in (401, 404, 405), path                 # tout le reste exige toujours un jeton
    assert httpx.get(GATEWAY + "/v1/catalog/graphql", timeout=30).status_code == 401
    assert httpx.post(GATEWAY + body["path"], timeout=30).status_code in (405, 401), "lecture seule : GET et HEAD"
    assert httpx.delete(GATEWAY + body["path"], timeout=30).status_code in (405, 401)


def test_removing_a_photo_removes_the_reference_and_keeps_the_shared_library_image(tokens, product):
    p, made = product
    body = sent(product, upload(tokens["catalog_manager"], p["productId"], jpeg((90, 90, 90))))
    assert gw(tokens["catalog_manager"], "DELETE", f"/v1/catalog/products/{p['productId']}/images/{body['id']}").status_code == 204
    made.clear()
    assert images_of(tokens, p["sku"]) == [] and httpx.get(GATEWAY + body["path"], timeout=30).status_code == 200          # réutilisable depuis la bibliothèque
    assert gw(tokens["catalog_manager"], "DELETE", f"/v1/catalog/products/{p['productId']}/images/{body['id']}").status_code == 404
    assert gw(tokens["catalog_manager"], "DELETE", f"/v1/catalog/library/{body['id']}").status_code == 204                  # plus aucun produit ne l'affiche
    assert httpx.get(GATEWAY + body["path"], timeout=30).status_code == 404


def test_a_product_created_without_any_photo_works_and_shows_no_image(tokens, product):
    p, _ = product
    assert images_of(tokens, p["sku"]) == [], "laisser vide est un état valide : la boutique affiche « Photo indisponible »"


def env_value(name: str) -> str:
    for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
        if line.startswith(name + "="):
            return line.split("=", 1)[1].strip()
    raise KeyError(name)


def test_the_images_bucket_is_isolated_from_the_data_lake_zones():
    lake = Minio("127.0.0.1:19000", access_key=env_value("MINIO_SPARK_ACCESS_KEY"), secret_key=env_value("MINIO_SPARK_SECRET_KEY"), secure=False)
    images = Minio("127.0.0.1:19000", access_key=env_value("MINIO_IMAGES_ACCESS_KEY"), secret_key=env_value("MINIO_IMAGES_SECRET_KEY"), secure=False)
    assert list(images.list_objects("product-images")) is not None                                      # le compte des images voit SON compartiment
    for zone in ("raw", "staging", "curated", "consumption"):
        with pytest.raises(S3Error) as e:
            list(images.list_objects(zone))
        assert e.value.code == "AccessDenied", f"le compte des images ne doit rien voir de la zone {zone}"
    with pytest.raises(S3Error) as e:
        list(lake.list_objects("product-images"))
    assert e.value.code == "AccessDenied", "le compte du pipeline ne doit pas lire les photographies"
    with pytest.raises(S3Error):
        images.put_object("curated", f"intrusion-{uuid.uuid4().hex}.txt", io.BytesIO(b"x"), 1)         # ni écrire dans le lac

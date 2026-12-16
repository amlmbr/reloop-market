"""Routes des photographies (ADR-038) : droits, validation, provenance obligatoire, stockage indisponible, aucun fichier orphelin. Stockage, jeton et base sont simulés :
la vraie chaîne (MinIO, passerelle, back-office) est vérifiée par les tests d'intégration et de bout en bout."""
import io

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image

from app.core.config import Settings
from app.core.middleware import CorrelationMiddleware
from app.exceptions import Conflict
from app.routers import images
from app.services.referentials import Referentials
from app.security import AuthError, Principal

ROLES = {"admin-token": {"admin"}, "manager-token": {"catalog_manager"}, "sales-token": {"sales"}, "customer-token": {"customer"}}


class FakeValidator:
    def validate(self, token: str) -> Principal:
        if token not in ROLES:
            raise AuthError("jeton invalide")
        return Principal(subject=f"sub-{token}", roles=frozenset(ROLES[token]), username=token)


class FakeStore:
    def __init__(self):
        self.objects: dict[str, bytes] = {}
        self.fail_put = False

    async def put(self, key, data, content_type):
        if self.fail_put:
            raise OSError("MinIO injoignable")
        self.objects[key] = data

    async def get(self, key):
        return self.objects.get(key)

    async def delete(self, key):
        self.objects.pop(key, None)

    async def available(self):
        return True


class FakeService:
    def __init__(self):
        self.products = {7: {"product_id": 7, "version": 3, "images": [], "archived_at": None},
                         8: {"product_id": 8, "version": 1, "images": [], "archived_at": "2026-01-01"},
                         9: {"product_id": 9, "version": 1, "images": [{"path": "/photos/RL-PH-01", "is_placeholder": False}], "archived_at": None}}
        self.conflict = False
        self.winner_first = False                                   # simule un envoi identique simultané qui gagne la course

    async def get(self, product_id):
        p = self.products.get(product_id)
        return dict(p, images=list(p["images"])) if p else None

    async def update(self, product_id, data, expected_version):
        if self.winner_first:
            self.products[product_id]["images"] = data["images"]
            self.winner_first = False
            raise Conflict("version obsolète")
        if self.conflict:
            raise Conflict("version obsolète")
        p = self.products[product_id]
        p["images"], p["version"] = data["images"], p["version"] + 1
        return p


def jpeg(size=(320, 240)) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", size, (20, 120, 60)).save(out, "JPEG")
    return out.getvalue()


class FakeMedia:
    """Bibliothèque en mémoire : mêmes opérations que repositories/media_repository.py."""

    def __init__(self, service):
        self.docs: dict[str, dict] = {}
        self.service = service

    async def get(self, image_id):
        return self.docs.get(image_id)

    async def insert(self, doc):
        if doc["_id"] in self.docs:
            return False
        self.docs[doc["_id"]] = dict(doc)
        return True

    async def update(self, image_id, sets):
        self.docs[image_id].update(sets)
        return self.docs[image_id]

    async def delete(self, image_id):
        self.docs.pop(image_id, None)

    async def find(self, filters, page, page_size):
        from app.repositories.media_repository import query_of
        query = query_of(filters)

        def matches(d):
            for key, wanted in query.items():
                if key == "$or":
                    continue
                value = d.get(key)
                if wanted not in (value if isinstance(value, list) else [value]):
                    return False
            return not filters.get("q") or filters["q"].lower() in (d.get("title", "") + d.get("description", "") + d.get("manufacturer", "") + d.get("model", "")).lower()

        found = [d for d in self.docs.values() if matches(d)]
        return found[(page - 1) * page_size: page * page_size], len(found)

    async def facets(self):
        return {"manufacturers": sorted({d["manufacturer"] for d in self.docs.values() if d.get("manufacturer")}), "models": sorted({d["model"] for d in self.docs.values() if d.get("model")})}

    async def used_by(self, image_id, path):
        return sorted(pid for pid, p in self.service.products.items() if any(i.get("library_id") == image_id or i.get("path") == path for i in p["images"]))


FORM = {"representation": "model", "alt": "Vanne papillon en acier", "credit": "ReLoop Market", "license": "Photo propre", "source": ""}


@pytest.fixture()
def env():
    app = FastAPI()
    app.add_middleware(CorrelationMiddleware)
    images.install(app)
    app.state.validator, app.state.settings = FakeValidator(), Settings(image_max_bytes=200_000)
    app.state.service, app.state.images = FakeService(), FakeStore()
    app.state.service.referentials = Referentials()
    app.state.media = FakeMedia(app.state.service)
    return app, TestClient(app)


def post(client, token="manager-token", product=7, data=None, form=None, name="photo.jpg"):
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    return client.post(f"/v1/catalog/products/{product}/images", headers=headers, data=form if form is not None else FORM,
                       files={"file": (name, data if data is not None else jpeg(), "image/jpeg")})


def test_a_catalog_manager_uploads_a_photo_that_then_belongs_to_the_product_and_is_publicly_readable(env):
    app, client = env
    r = post(client)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["path"] == f"/v1/catalog/images/{body['id']}.jpg" and body["representation"] == "model" and body["isPlaceholder"] is False
    assert (body["width"], body["height"]) == (320, 240) and body["credit"] == "ReLoop Market" and body["license"] == "Photo propre"
    stored = app.state.service.products[7]
    assert stored["version"] == 4 and stored["images"][0]["path"] == body["path"] and stored["images"][0]["asset_id"] == f"UP-{body['id']}"
    anonymous = client.get(body["path"])                                                # lecture PUBLIQUE : aucune connexion
    assert anonymous.status_code == 200 and anonymous.headers["content-type"] == "image/jpeg"
    assert "immutable" in anonymous.headers["cache-control"] and anonymous.headers["x-content-type-options"] == "nosniff"
    assert anonymous.content[:2] == b"\xff\xd8"


def test_an_administrator_may_upload_too(env):
    assert post(env[1], token="admin-token").status_code == 201


@pytest.mark.parametrize("token,status", [(None, 401), ("faux-jeton", 401), ("sales-token", 403), ("customer-token", 403)])
def test_only_admin_and_catalog_manager_may_upload(env, token, status):
    app, client = env
    assert post(client, token=token).status_code == status
    assert app.state.images.objects == {} and app.state.service.products[7]["images"] == []


@pytest.mark.parametrize("token,status", [(None, 401), ("faux-jeton", 401), ("sales-token", 403), ("customer-token", 403)])
def test_authentication_comes_before_form_validation_so_a_stranger_learns_nothing_about_the_fields(env, token, status):
    """Une requête SANS aucun champ de formulaire : l'appelant non autorisé reçoit 401 ou 403, jamais la liste des champs attendus (422 de validation)."""
    app, client = env
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    response = client.post("/v1/catalog/products/7/images", headers=headers)
    assert response.status_code == status and "Field required" not in response.text and "body" not in response.text.lower().replace("bearer", "")
    assert app.state.images.objects == {}


def test_an_authorised_caller_who_omits_the_file_gets_a_clear_422(env):
    app, client = env
    response = client.post("/v1/catalog/products/7/images", headers={"Authorization": "Bearer manager-token"}, data={"representation": "model", "alt": "a", "credit": "c", "license": "l"})
    assert response.status_code == 422 and response.json()["code"] == "missing_field"


@pytest.mark.parametrize("missing", ["alt", "credit", "license", "representation"])
def test_provenance_is_mandatory_a_photo_without_it_is_refused(env, missing):
    app, client = env
    form = {k: v for k, v in FORM.items() if k != missing}
    r = post(client, form=form)
    assert r.status_code == 422 and app.state.images.objects == {}


def test_blank_provenance_and_unknown_representation_are_refused(env):
    _, client = env
    r = post(client, form={**FORM, "credit": "   "})
    assert r.status_code == 422 and r.json()["code"] == "missing_field"
    r = post(client, form={**FORM, "representation": "ai-generated"})
    assert r.status_code == 422 and r.json()["code"] == "bad_representation"


def test_files_that_are_not_images_are_refused_and_nothing_is_stored(env):
    app, client = env
    for payload, status in [(b"<svg onload=alert(1)/>", 422), (b"MZ\x90\x00" + b"\x00" * 200, 422)]:
        assert post(client, data=payload, name="photo.jpg").status_code == status
    gif = io.BytesIO()
    Image.new("RGB", (10, 10)).save(gif, "GIF")
    assert post(client, data=gif.getvalue(), name="photo.jpg").status_code == 415
    assert app.state.images.objects == {} and app.state.service.products[7]["images"] == []


def test_a_file_over_the_size_limit_is_refused_with_413(env):
    r = post(env[1], data=b"\xff\xd8" + b"0" * 300_000)
    assert r.status_code == 413 and r.json()["code"] == "too_large"


def test_unknown_archived_and_full_products(env):
    app, client = env
    assert post(client, product=404).status_code == 404
    assert post(client, product=8).status_code == 409 and post(client, product=8).json()["code"] == "product_archived"
    app.state.settings = Settings(image_max_per_product=1)
    assert post(client, product=9).status_code == 409 and post(client, product=9).json()["code"] == "too_many_images"
    assert app.state.images.objects == {}


def test_without_storage_the_upload_answers_503_and_the_product_is_untouched(env):
    app, client = env
    app.state.images = None
    r = post(client)
    assert r.status_code == 503 and r.json()["code"] == "image_storage_unavailable"
    assert app.state.service.products[7]["images"] == [] and client.get("/v1/catalog/images/" + "a" * 32 + ".jpg").status_code == 503


def test_a_storage_failure_during_the_upload_is_a_503_not_a_half_created_image(env):
    app, client = env
    app.state.images.fail_put = True
    assert post(client).status_code == 503
    assert app.state.service.products[7]["images"] == [] and app.state.service.products[7]["version"] == 3


def test_a_concurrent_edit_leaves_no_orphan_file(env):
    app, client = env
    app.state.service.conflict = True
    r = post(client)
    assert r.status_code == 409 and r.json()["code"] == "product_changed" and app.state.service.products[7]["images"] == []
    # le fichier n'est pas orphelin : il est référencé par la bibliothèque et peut être réutilisé
    assert list(app.state.images.objects) == [f"{i}.jpg" for i in app.state.media.docs]


@pytest.mark.parametrize("path", ["/v1/catalog/images/not-an-id.jpg", "/v1/catalog/images/" + "f" * 32 + ".jpg", "/v1/catalog/images/..%2f..%2fetc%2fpasswd.jpg"])
def test_reading_an_unknown_or_malformed_identifier_is_404(env, path):
    assert env[1].get(path).status_code == 404


def test_removing_a_photo_from_a_product_keeps_the_shared_file_in_the_library(env):
    app, client = env
    image = post(client).json()
    r = client.delete(f"/v1/catalog/products/7/images/{image['id']}", headers={"Authorization": "Bearer manager-token"})
    assert r.status_code == 204 and app.state.service.products[7]["images"] == []
    assert client.get(image["path"]).status_code == 200 and image["id"] in app.state.media.docs          # réutilisable


def test_removal_needs_the_right_role_and_cannot_touch_the_catalog_photos_of_the_repository(env):
    app, client = env
    image = post(client).json()
    assert client.delete(f"/v1/catalog/products/7/images/{image['id']}", headers={"Authorization": "Bearer sales-token"}).status_code == 403
    assert client.delete(f"/v1/catalog/products/7/images/{image['id']}").status_code == 401
    assert client.delete("/v1/catalog/products/9/images/" + "a" * 32, headers={"Authorization": "Bearer admin-token"}).status_code == 404    # /photos/RL-PH-01 : non envoyée ici
    assert len(app.state.service.products[9]["images"]) == 1 and len(app.state.images.objects) == 1


def test_the_same_photo_sent_twice_exists_once_and_the_second_answer_says_so(env):
    app, client = env
    first, second = post(client), post(client)
    assert first.status_code == 201 and second.status_code == 200 and second.headers["idempotent-replay"] == "true"
    assert first.json()["id"] == second.json()["id"] and len(app.state.service.products[7]["images"]) == 1
    assert app.state.service.products[7]["version"] == 4 and len(app.state.images.objects) == 1          # une seule mise à jour, un seul fichier


def test_the_same_file_on_two_products_is_stored_once_and_removing_it_from_one_never_breaks_the_other(env):
    app, client = env
    app.state.service.products[10] = {"product_id": 10, "version": 1, "images": [], "archived_at": None}
    a, b = post(client, product=7).json(), post(client, product=10).json()
    assert a["id"] == b["id"] and len(app.state.images.objects) == 1 and len(app.state.media.docs) == 1      # aucun doublon d'import
    assert client.delete(f"/v1/catalog/products/7/images/{a['id']}", headers={"Authorization": "Bearer manager-token"}).status_code == 204
    assert [i["library_id"] for i in app.state.service.products[10]["images"]] == [b["id"]] and client.get(b["path"]).status_code == 200


def test_two_identical_uploads_at_once_end_with_one_image_and_both_succeed(env):
    app, client = env
    app.state.service.winner_first = True                      # l'autre requête identique enregistre la fiche pendant la nôtre
    r = post(client)
    assert r.status_code == 200 and r.headers["idempotent-replay"] == "true"
    assert len(app.state.service.products[7]["images"]) == 1 and len(app.state.images.objects) == 1   # le fichier N'EST PAS supprimé : la fiche le référence


def test_head_answers_like_get_without_a_body_and_other_methods_are_refused(env):
    app, client = env
    body = post(client).json()
    head = client.head(body["path"])
    assert head.status_code == 200 and head.headers["content-type"] == "image/jpeg" and head.content == b""
    assert client.post(body["path"]).status_code == 405 and client.delete(body["path"]).status_code == 405

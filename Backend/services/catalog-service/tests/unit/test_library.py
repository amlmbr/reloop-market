"""Bibliothèque d'images et référentiels : droits côté serveur, métadonnées obligatoires, filtres, pagination, association et retrait sans supprimer une image partagée.
Stockage, jeton et base sont simulés (voir test_images_router) ; la vraie chaîne est vérifiée sur la pile."""
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.middleware import CorrelationMiddleware
from app.routers import images, library
from app.services.referentials import Referentials
from test_images_router import FakeMedia, FakeService, FakeStore, FakeValidator, jpeg

MANAGER = {"Authorization": "Bearer manager-token"}
ADMIN = {"Authorization": "Bearer admin-token"}
META = {"title": "Pompe doseuse vue de face", "alt": "Pompe doseuse", "representation": "family", "license": "CC0", "credit": "Auteur d'essai", "rights_declared": "true",
        "sectors": "INDUSTRIAL", "categories": "PUMP", "manufacturer": "Aerolis-test", "model": "X200", "description": "essai"}


@pytest.fixture()
def env():
    app = FastAPI()
    app.add_middleware(CorrelationMiddleware)
    images.install(app)
    app.include_router(library.router)
    app.state.validator, app.state.settings = FakeValidator(), Settings(image_max_bytes=200_000)
    app.state.service, app.state.images = FakeService(), FakeStore()
    app.state.service.referentials = Referentials()

    async def published_by_sector():
        return {"industrial": 2}

    app.state.service.published_by_sector = published_by_sector
    app.state.media = FakeMedia(app.state.service)
    return app, TestClient(app)


def add(client, data=None, headers=MANAGER, content=None):
    return client.post("/v1/catalog/library", headers=headers, data=META if data is None else data, files={"file": ("p.jpg", content or jpeg(), "image/jpeg")})


def test_an_imported_image_is_listed_with_its_metadata_and_imported_only_once(env):
    app, client = env
    first, second = add(client), add(client)
    assert (first.status_code, second.status_code) == (201, 200) and first.json()["id"] == second.json()["id"] and len(app.state.images.objects) == 1
    page = client.get("/v1/catalog/library", headers=MANAGER).json()
    item = page["items"][0]
    assert page["total"] == 1 and item["sectors"] == ["INDUSTRIAL"] and item["categories"] == ["PUMP"] and item["manufacturer"] == "Aerolis-test" and item["usedBy"] == []
    assert page["facets"] == {"manufacturers": ["Aerolis-test"], "models": ["X200"]}


@pytest.mark.parametrize("missing", ["title", "alt", "license", "credit", "representation", "rights_declared"])
def test_provenance_and_the_declaration_of_rights_are_mandatory(env, missing):
    app, client = env
    r = add(client, data={k: v for k, v in META.items() if k != missing})
    assert r.status_code == 422 and app.state.images.objects == {} and app.state.media.docs == {}


@pytest.mark.parametrize("field,value", [("sectors", "SPACE"), ("categories", "TOASTER"), ("representation", "ai")])
def test_a_value_outside_the_referentials_is_refused(env, field, value):
    app, client = env
    assert add(client, data={**META, field: value}).status_code == 422 and app.state.media.docs == {}


def test_a_file_that_is_not_an_image_is_refused(env):
    app, client = env
    assert add(client, content=b"<svg onload=alert(1)/>").status_code == 422 and app.state.images.objects == {}


@pytest.mark.parametrize("token,status", [(None, 401), ("sales-token", 403), ("customer-token", 403)])
def test_only_catalog_writers_reach_the_library(env, token, status):
    app, client = env
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    assert client.get("/v1/catalog/library", headers=headers).status_code == status
    assert add(client, headers=headers).status_code == status
    assert client.post("/v1/catalog/products/7/images/library", headers=headers, json={"image_id": "x"}).status_code == status
    assert client.delete("/v1/catalog/library/" + "a" * 32, headers=headers).status_code == status
    assert app.state.images.objects == {}


def test_filters_and_pagination(env):
    _, client = env
    add(client)
    add(client, data={**META, "title": "Capteur", "sectors": "AUTOMOTIVE", "categories": "SENSOR", "manufacturer": "", "model": ""}, content=jpeg((200, 200)))
    def total(**params):
        return client.get("/v1/catalog/library", headers=MANAGER, params=params).json()["total"]
    assert total() == 2 and total(sector="AUTOMOTIVE") == 1 and total(category="pump") == 1 and total(representation="model") == 0 and total(q="capteur") == 1
    second = client.get("/v1/catalog/library", headers=MANAGER, params={"page": 2, "page_size": 1}).json()
    assert second["total"] == 2 and len(second["items"]) == 1
    assert client.get("/v1/catalog/library", headers=MANAGER, params={"page_size": 500}).status_code == 422


def test_attach_replace_detach_and_delete_only_when_unused(env):
    app, client = env
    a = add(client).json()["id"]
    b = add(client, content=jpeg((100, 100))).json()["id"]
    attach = lambda image, **more: client.post("/v1/catalog/products/7/images/library", headers=MANAGER, json={"image_id": image, **more})
    assert attach(a).status_code == 201 and attach(a).status_code == 200                 # idempotent
    assert attach(b).status_code == 201 and len(app.state.service.products[7]["images"]) == 2
    assert attach(b, replace=True).status_code == 201 and [i["library_id"] for i in app.state.service.products[7]["images"]] == [b]
    assert client.delete("/v1/catalog/library/" + b, headers=MANAGER).status_code == 409      # encore affichée
    assert client.delete(f"/v1/catalog/products/7/images/{b}", headers=MANAGER).status_code == 204 and b in app.state.media.docs
    assert client.delete("/v1/catalog/library/" + b, headers=MANAGER).status_code == 204 and f"{b}.jpg" not in app.state.images.objects
    assert attach("f" * 32).status_code == 404


def test_referentials_are_readable_by_everyone_signed_in_and_writable_by_the_administration_only(env):
    _, client = env
    body = client.get("/v1/catalog/referentials", headers={"Authorization": "Bearer customer-token"}).json()
    sectors = {s["code"]: s for s in body["sectors"]}
    assert [s["code"] for s in body["sectors"]][:2] == ["AUTOMOTIVE", "AERONAUTICS"] and sectors["INDUSTRIAL"]["productCount"] == 2 and sectors["AGRICULTURE"]["productCount"] == 0
    new = {"code": "medical", "label": "Matériel médical", "priority": 70}
    assert client.post("/v1/catalog/referentials/sector", headers=MANAGER, json=new).status_code == 403
    assert client.post("/v1/catalog/referentials/sector", json=new).status_code == 401
    assert client.post("/v1/catalog/referentials/sector", headers=ADMIN, json=new).status_code == 201
    assert client.post("/v1/catalog/referentials/sector", headers=ADMIN, json=new).status_code == 409
    assert client.patch("/v1/catalog/referentials/sector/medical", headers=ADMIN, json={"active": False}).json()["active"] is False
    assert "MEDICAL" not in [s["code"] for s in client.get("/v1/catalog/referentials", headers={"Authorization": "Bearer customer-token"}).json()["sectors"]]

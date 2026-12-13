"""Matrice complète des droits des routes ajoutées avec les photographies (ADR-038) et l'activité du panier (ADR-039) : chaque méthode, chaque route, CHAQUE rôle,
sur le service direct ET par la passerelle. Les rôles autorisés sont écrits ICI en dur et comparés au contrat (`x-roles`) : ni la table de correspondance route → service
du test de conformité, ni le contrat ne peuvent à eux seuls faire passer un contrôle d'accès affaibli.

  anonyme : 401 ; rôle non autorisé : 403 (avant toute validation du corps : un étranger n'apprend rien sur les champs attendus) ;
  rôle autorisé : jamais 401 ni 403 (202 pour un panier valide ; 422 pour un envoi sans fichier ; 404 pour un produit inconnu) ; mauvaise méthode : 404 ou 405."""
from pathlib import Path

import httpx
import pytest
import yaml

from conftest import auth
from test_nginx_gateway import GATEWAY

SPEC = yaml.safe_load((Path(__file__).resolve().parents[3] / "Backend" / "contracts" / "openapi" / "reloop-api.v1.yaml").read_text(encoding="utf-8"))
ROLES = ("admin", "catalog_manager", "analyst", "logistics", "sales", "customer", "service_account", "courier")
TARGETS = {"service direct": {"cart": "http://127.0.0.1:8001", "image": "http://127.0.0.1:8004"}, "passerelle": {"cart": GATEWAY, "image": GATEWAY}}
IMAGE_ID = "0123456789abcdef0123456789abcdef"

CART = ("post", "/v1/carts/activity", {"customer"})
UPLOAD = ("post", "/v1/catalog/products/{product_id}/images", {"admin", "catalog_manager"})
REMOVE = ("delete", "/v1/catalog/products/{product_id}/images/{image_id}", {"admin", "catalog_manager"})


@pytest.mark.parametrize("method,path,roles", [CART, UPLOAD, REMOVE])
def test_the_contract_declares_exactly_the_expected_roles(method, path, roles):
    assert set(SPEC["paths"][path][method]["x-roles"]) == roles


def call(target, kind, method, path, token=None, **kw):
    headers = {**(auth(token) if token else {}), **kw.pop("headers", {})}
    return httpx.request(method.upper(), TARGETS[target][kind] + path, headers=headers, timeout=30, **kw)


@pytest.mark.parametrize("target", TARGETS)
def test_cart_activity_role_matrix(tokens, target):
    body = {"items": []}                                   # un panier vidé : valide, sans effet durable sur le client de démonstration
    anonymous = call(target, "cart", "post", "/v1/carts/activity", json=body, headers={"Idempotency-Key": "role-matrix-0001"})
    assert anonymous.status_code == 401
    for n, role in enumerate(ROLES):
        r = call(target, "cart", "post", "/v1/carts/activity", tokens[role], json=body, headers={"Idempotency-Key": f"role-matrix-{target[:3]}-{role}-{n}-{id(tokens)}"})
        assert (r.status_code == 202) if role in CART[2] else (r.status_code == 403), (target, role, r.status_code, r.text[:120])
    for method in ("get", "put", "patch", "delete"):
        for role in ("customer", "admin"):
            assert call(target, "cart", method, "/v1/carts/activity", tokens[role]).status_code in (404, 405), (target, method, role)


@pytest.mark.parametrize("target", TARGETS)
def test_photo_upload_role_matrix_authenticates_before_it_validates(tokens, target):
    path = "/v1/catalog/products/999999999/images"
    assert call(target, "image", "post", path).status_code == 401
    assert call(target, "image", "post", path, "jeton-invalide").status_code == 401
    for role in ROLES:
        r = call(target, "image", "post", path, tokens[role])            # SANS formulaire : ce qui répond montre l'étape atteinte
        if role in UPLOAD[2]:
            assert r.status_code == 422 and "missing_field" in r.text, (target, role, r.status_code, r.text[:120])       # authentifié et autorisé : c'est la validation qui répond
        else:
            assert r.status_code == 403 and "missing_field" not in r.text and "Field required" not in r.text, (target, role, r.status_code, r.text[:120])


@pytest.mark.parametrize("target", TARGETS)
def test_photo_removal_role_matrix(tokens, target):
    path = f"/v1/catalog/products/999999999/images/{IMAGE_ID}"
    assert call(target, "image", "delete", path).status_code == 401
    for role in ROLES:
        r = call(target, "image", "delete", path, tokens[role])
        assert (r.status_code == 404) if role in REMOVE[2] else (r.status_code == 403), (target, role, r.status_code, r.text[:120])


@pytest.mark.parametrize("target", TARGETS)
def test_photo_reading_is_public_and_read_only(tokens, target):
    path = f"/v1/catalog/images/{IMAGE_ID}.jpg"
    assert call(target, "image", "get", path).status_code == 404                         # publique : pas 401 sans jeton (l'image n'existe pas)
    assert call(target, "image", "get", path, tokens["customer"]).status_code == 404
    assert call(target, "image", "head", path).status_code in (200, 404)
    if target == "passerelle":
        for method in ("post", "put", "delete", "patch"):
            assert call(target, "image", method, path, tokens["admin"]).status_code == 405, method    # la route publique n'accepte que GET et HEAD

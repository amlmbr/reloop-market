"""auth-service sans réseau : Keycloak simulé par un transport httpx, jetons signés par une clé RSA générée pour le test."""
import json
import time

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from app.clients import KeycloakClient
from app.core.config import Settings
from app.main import create_app
from app.security import JwksCache

KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
CLIENT = {"client_id": "reloop-customer-web", "redirect_uri": "http://localhost:8081/auth/callback"}
VERIFIER = "v" * 64


def make(handler):
    settings = Settings()
    jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(KEY.public_key())) | {"kid": "k1", "use": "sig"}
    keys = JwksCache(fetch=lambda: {"keys": [jwk]})
    kc = KeycloakClient(settings.internal_oidc, transport=httpx.MockTransport(handler))
    return TestClient(create_app(settings, keys, kc), follow_redirects=False), settings


def token(settings, **over):
    claims = {"iss": settings.issuer, "aud": "reloop-api", "sub": "u1", "exp": int(time.time()) + 60, "typ": "Bearer",
              "roles": ["logistics"], "azp": "reloop-admin-web"} | over
    return jwt.encode(claims, KEY, algorithm="RS256", headers={"kid": "k1"})


def never(request):
    raise AssertionError("Keycloak ne devait pas être appelé")


def test_configuration_lists_only_public_pkce_clients():
    client, settings = make(never)
    body = client.get("/v1/auth/config").json()
    assert body["issuer"] == settings.issuer and body["code_challenge_method"] == "S256"
    assert {c["client_id"] for c in body["clients"]} == set(settings.clients)


def test_authorize_redirects_to_keycloak_with_pkce_and_refuses_another_return_address():
    client, settings = make(never)
    ok = client.get("/v1/auth/authorize", params=CLIENT | {"state": "s" * 12, "code_challenge": "c" * 43})
    assert ok.status_code == 302 and ok.headers["location"].startswith(settings.issuer) and "code_challenge_method=S256" in ok.headers["location"]
    bad = client.get("/v1/auth/authorize", params=CLIENT | {"redirect_uri": "https://evil.example/cb", "state": "s" * 12, "code_challenge": "c" * 43})
    assert bad.status_code == 400 and bad.json()["code"] == "REDIRECT_URI_MISMATCH"


def test_token_exchange_forwards_the_verifier_and_is_never_cached():
    seen = {}

    def handler(request):
        seen.update(dict(httpx.QueryParams(request.content.decode())))
        return httpx.Response(200, json={"access_token": "a", "refresh_token": "r", "token_type": "Bearer", "expires_in": 900})

    client, _ = make(handler)
    r = client.post("/v1/auth/token", json=CLIENT | {"code": "abc", "code_verifier": VERIFIER})
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store" and r.json()["access_token"] == "a"
    assert seen["grant_type"] == "authorization_code" and seen["code_verifier"] == VERIFIER and "client_secret" not in seen


@pytest.mark.parametrize("path,body", [
    ("/v1/auth/token", CLIENT | {"code": "abc", "code_verifier": VERIFIER, "client_id": "reloop-orders-service"}),
    ("/v1/auth/refresh", {"client_id": "reloop-orders-service", "refresh_token": "r"}),
])
def test_a_confidential_or_unknown_client_is_refused_without_calling_keycloak(path, body):
    client, _ = make(never)
    assert client.post(path, json=body).json()["code"] == "UNKNOWN_CLIENT"


def test_there_is_no_password_login():
    client, _ = make(never)
    r = client.post("/v1/auth/token", json=CLIENT | {"code": "abc", "code_verifier": VERIFIER, "username": "x", "password": "y"})
    assert r.status_code == 422 and r.json()["detail"] == "champs invalides : password, username"


def test_a_used_code_gives_invalid_grant_and_keycloak_failure_gives_503():
    client, _ = make(lambda r: httpx.Response(400, json={"error": "invalid_grant", "error_description": "Code not valid"}))
    r = client.post("/v1/auth/token", json=CLIENT | {"code": "abc", "code_verifier": VERIFIER})
    assert r.status_code == 400 and r.json()["code"] == "INVALID_GRANT" and "Code not valid" not in r.text
    down, _ = make(lambda r: httpx.Response(502))
    assert down.post("/v1/auth/refresh", json={"client_id": CLIENT["client_id"], "refresh_token": "r"}).status_code == 503


def test_logout_is_replayable():
    client, _ = make(lambda r: httpx.Response(400, json={"error": "invalid_grant"}))
    body = {"client_id": CLIENT["client_id"], "refresh_token": "r"}
    assert client.post("/v1/auth/logout", json=body).status_code == 204 == client.post("/v1/auth/logout", json=body).status_code


def test_me_and_roles_need_a_valid_access_token():
    client, settings = make(never)
    assert client.get("/v1/auth/me").status_code == 401
    assert client.get("/v1/auth/me", headers={"Authorization": f"Bearer {token(settings, typ='ID')}"}).status_code == 401
    good = {"Authorization": f"Bearer {token(settings)}"}
    me = client.get("/v1/auth/me", headers=good).json()
    assert me["subject"] == "u1" and me["roles"] == ["logistics"]
    granted = {r["name"]: r["granted"] for r in client.get("/v1/auth/roles", headers=good).json()["items"]}
    assert granted["logistics"] is True and granted["admin"] is False

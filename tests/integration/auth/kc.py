"""Client de test Keycloak : joue réellement le parcours Authorization Code + PKCE S256 (sans navigateur), le
Client Credentials et l'API d'administration. Utilise le vrai Keycloak local ; aucun jeton simulé."""
from __future__ import annotations

import base64
import hashlib
import html
import os
import re
import secrets
import sys
import urllib.parse
from dataclasses import dataclass
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "Backend" / "data" / "database"))
from common import env  # noqa: E402

PORT = os.environ.get("KEYCLOAK_PORT", "18080")
BASE = f"http://localhost:{PORT}"
ISSUER = os.environ.get("KEYCLOAK_PUBLIC_URL", BASE).rstrip("/") + "/realms/reloop"
OIDC = f"{ISSUER}/protocol/openid-connect"

REDIRECTS = {
    "reloop-customer-web": "http://localhost:8081/auth/callback",
    "reloop-admin-web": "http://localhost:8082/auth/callback",
    "reloop-customer-mobile": "reloopcustomer://auth/callback",
}


class LoginRefused(Exception):
    def __init__(self, error: str, description: str = ""):
        super().__init__(f"{error}: {description}")
        self.error, self.description = error, description


@dataclass
class Tokens:
    access_token: str
    refresh_token: str | None
    id_token: str | None
    raw: dict


def _pkce() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return verifier, challenge


def authorize_url(client_id: str, redirect_uri: str | None = None, challenge: str | None = None, method: str = "S256",
                  state: str = "st", response_type: str = "code", extra: dict | None = None) -> str:
    params = {"client_id": client_id, "response_type": response_type, "scope": "openid", "state": state, "nonce": secrets.token_urlsafe(8),
              "redirect_uri": redirect_uri or REDIRECTS[client_id]}
    if challenge:
        params.update(code_challenge=challenge, code_challenge_method=method)
    params.update(extra or {})
    return f"{OIDC}/auth?{urllib.parse.urlencode(params)}"


def _location_params(resp: httpx.Response) -> dict:
    loc = resp.headers["location"]
    parsed = urllib.parse.urlparse(loc)
    return {k: v[0] for k, v in urllib.parse.parse_qs(parsed.query or parsed.fragment).items()}


def login(client_id: str, username: str, password: str, *, wrong_verifier: bool = False) -> Tokens:
    """Authorization Code + PKCE S256 : page de connexion Keycloak, callback, échange du code avec le vérificateur."""
    verifier, challenge = _pkce()
    redirect = REDIRECTS[client_id]
    with httpx.Client(follow_redirects=False, timeout=20) as s:
        r = s.get(authorize_url(client_id, challenge=challenge, state="state-1"))
        if r.status_code in (302, 303):  # erreur renvoyée directement au client (ex. paramètres refusés)
            p = _location_params(r)
            raise LoginRefused(p.get("error", "?"), p.get("error_description", ""))
        assert r.status_code == 200, f"page de connexion attendue, reçu {r.status_code}"
        action = re.search(r'<form[^>]+id="kc-form-login"[^>]+action="([^"]+)"', r.text) or re.search(r'action="([^"]*login-actions/authenticate[^"]*)"', r.text)
        assert action, "formulaire de connexion Keycloak introuvable"
        # Keycloak pose ses cookies de session avec l'attribut Secure même en HTTP : un navigateur les accepte sur localhost
        # (contexte sécurisé), le cookie jar de Python ne les renvoie pas en HTTP. On les transmet donc explicitement.
        cookie = "; ".join(f"{c.name}={c.value}" for c in s.cookies.jar)
        r2 = s.post(html.unescape(action.group(1)), data={"username": username, "password": password, "credentialId": ""},
                    headers={"Cookie": cookie})
        if r2.status_code == 200:
            raise LoginRefused("invalid_credentials", "identifiants refusés par Keycloak")
        assert r2.status_code in (302, 303), r2.status_code
        assert r2.headers["location"].startswith(redirect), f"callback inattendu : {r2.headers['location'][:80]}"
        p = _location_params(r2)
        if "error" in p:
            raise LoginRefused(p["error"], p.get("error_description", ""))
        assert p["state"] == "state-1", "le paramètre state doit être renvoyé tel quel"
        tok = httpx.post(f"{OIDC}/token", data={"grant_type": "authorization_code", "code": p["code"], "redirect_uri": redirect,
                                                "client_id": client_id, "code_verifier": "x" * 64 if wrong_verifier else verifier}, timeout=20)
        if tok.status_code != 200:
            raise LoginRefused(tok.json().get("error", "?"), tok.json().get("error_description", ""))
        d = tok.json()
        return Tokens(d["access_token"], d.get("refresh_token"), d.get("id_token"), d)


def refresh(client_id: str, refresh_token: str) -> httpx.Response:
    return httpx.post(f"{OIDC}/token", data={"grant_type": "refresh_token", "client_id": client_id, "refresh_token": refresh_token}, timeout=20)


def logout(client_id: str, tokens: Tokens) -> httpx.Response:
    redirect = {"reloop-customer-web": "http://localhost:8081/", "reloop-admin-web": "http://localhost:8082/"}[client_id]
    q = urllib.parse.urlencode({"client_id": client_id, "id_token_hint": tokens.id_token, "post_logout_redirect_uri": redirect})
    return httpx.get(f"{OIDC}/logout?{q}", follow_redirects=False, timeout=20)


def service_token() -> dict:
    r = httpx.post(f"{OIDC}/token", data={"grant_type": "client_credentials", "client_id": "reloop-orders-service",
                                          "client_secret": env("KEYCLOAK_ORDERS_CLIENT_SECRET")}, timeout=20)
    r.raise_for_status()
    return r.json()


def seed_password() -> str:
    return env("SEED_USER_PASSWORD")


class Admin:
    """API d'administration Keycloak (compte bootstrap, réservé aux tests d'intégration de l'infrastructure)."""

    def __init__(self):
        r = httpx.post(f"{BASE}/realms/master/protocol/openid-connect/token",
                       data={"grant_type": "password", "client_id": "admin-cli", "username": env("KEYCLOAK_ADMIN_USER"),
                             "password": env("KEYCLOAK_ADMIN_PASSWORD")}, timeout=20)
        r.raise_for_status()
        self.h = {"Authorization": f"Bearer {r.json()['access_token']}"}

    def get(self, path: str):
        r = httpx.get(f"{BASE}/admin/realms/reloop{path}", headers=self.h, timeout=20)
        r.raise_for_status()
        return r.json()

    def client(self, client_id: str) -> dict:
        return self.get(f"/clients?clientId={client_id}")[0]

    def put_client(self, rep: dict):
        httpx.put(f"{BASE}/admin/realms/reloop/clients/{rep['id']}", headers=self.h, json=rep, timeout=20).raise_for_status()

    def set_client_access_lifespan(self, client_id: str, seconds: int | None):
        rep = self.client(client_id)
        attrs = rep.setdefault("attributes", {})
        if seconds is None:
            attrs["access.token.lifespan"] = ""  # un PUT n'efface pas un attribut absent : la chaîne vide revient à la valeur du realm
        else:
            attrs["access.token.lifespan"] = str(seconds)
        self.put_client(rep)

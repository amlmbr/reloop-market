#!/usr/bin/env python3
"""Joue la connexion complète avec auth-service et Keycloak pour un compte de démonstration local, puis montre ce que porte le jeton.

    python scripts/auth_demo.py                          # logistics.demo : revendications, /v1/auth/me, rôles, déconnexion
    python scripts/auth_demo.py --user admin.demo
    python scripts/auth_demo.py --user customer.a --show-token   # affiche l'access token (15 min) pour Postman : ne pas le partager

Le mot de passe est lu dans le .env local (SEED_USER_PASSWORD) et n'est jamais affiché. Comptes de démonstration uniquement."""
from __future__ import annotations

import argparse
import base64
import hashlib
import html
import json
import re
import secrets
import sys
import urllib.parse
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "Backend" / "data" / "database"))
from common import env  # noqa: E402

AUTH = "http://127.0.0.1:18081/v1/auth"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--user", default="logistics.demo")
    parser.add_argument("--show-token", action="store_true")
    args = parser.parse_args()
    client_id = "reloop-customer-web" if args.user.startswith("customer.") else "reloop-admin-web"
    config = httpx.get(f"{AUTH}/config", timeout=10).raise_for_status().json()
    redirect = next(c["redirect_uri"] for c in config["clients"] if c["client_id"] == client_id)

    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    start = httpx.get(f"{AUTH}/authorize", params={"client_id": client_id, "redirect_uri": redirect, "state": secrets.token_urlsafe(16),
                                                   "code_challenge": challenge}, timeout=10)
    print(f"1. {AUTH}/authorize -> {start.status_code}, page de connexion Keycloak")
    with httpx.Client(follow_redirects=False, timeout=20) as web:
        page = web.get(start.headers["location"])
        action = re.search(r'action="([^"]*login-actions/authenticate[^"]*)"', page.text)
        if not action:
            print("page de connexion introuvable", file=sys.stderr)
            return 1
        cookie = "; ".join(f"{c.name}={c.value}" for c in web.cookies.jar)  # cookies « Secure » : Python ne les renvoie pas seul en HTTP
        done = web.post(html.unescape(action.group(1)), headers={"Cookie": cookie},
                        data={"username": args.user, "password": env("SEED_USER_PASSWORD"), "credentialId": ""})
    if done.status_code not in (302, 303):
        print("identifiants refusés par Keycloak", file=sys.stderr)
        return 1
    code = urllib.parse.parse_qs(urllib.parse.urlparse(done.headers["location"]).query)["code"][0]
    tokens = httpx.post(f"{AUTH}/token", json={"client_id": client_id, "code": code, "code_verifier": verifier, "redirect_uri": redirect},
                        timeout=20).raise_for_status().json()
    print(f"2. code échangé : access token ({tokens['expires_in']} s), refresh token, ID token")

    payload = tokens["access_token"].split(".")[1]
    claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
    print("3. revendications de l'access token :")
    print(json.dumps({k: claims.get(k) for k in ("iss", "aud", "azp", "sub", "roles", "typ", "iat", "exp")}, indent=2))
    bearer = {"Authorization": f"Bearer {tokens['access_token']}"}
    print("4. /v1/auth/me ->", httpx.get(f"{AUTH}/me", headers=bearer, timeout=10).json())
    if args.show_token:
        print("access token :", tokens["access_token"])
        print("(session laissée ouverte pour que le jeton reste utilisable)")
        return 0
    closed = httpx.post(f"{AUTH}/logout", json={"client_id": client_id, "refresh_token": tokens["refresh_token"]}, timeout=20)
    print(f"5. déconnexion -> {closed.status_code}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""auth-service avec le vrai Keycloak, à travers la gateway : redirection, page de connexion, code, jetons, profil, rotation, déconnexion."""
import html
import re
import urllib.parse

import httpx
import kc
from conftest import auth

BASE = "http://127.0.0.1:18081/v1/auth"
CLIENT = "reloop-admin-web"
REDIRECT = kc.REDIRECTS[CLIENT]


def _code_from_login_page(user):
    """Suit la redirection d'auth-service et remplit la page de connexion Keycloak, comme un navigateur. Renvoie (code, vérificateur)."""
    verifier, challenge = kc._pkce()
    go = httpx.get(f"{BASE}/authorize", params={"client_id": CLIENT, "redirect_uri": REDIRECT, "state": "etat-de-test", "code_challenge": challenge}, timeout=20)
    assert go.status_code == 302, go.text
    with httpx.Client(follow_redirects=False, timeout=20) as s:
        page = s.get(go.headers["location"])
        action = re.search(r'action="([^"]*login-actions/authenticate[^"]*)"', page.text)
        assert action, page.status_code
        cookie = "; ".join(f"{c.name}={c.value}" for c in s.cookies.jar)
        done = s.post(html.unescape(action.group(1)), data={"username": user, "password": kc.seed_password(), "credentialId": ""}, headers={"Cookie": cookie})
    back = urllib.parse.urlparse(done.headers["location"])
    params = urllib.parse.parse_qs(back.query)
    assert done.headers["location"].startswith(REDIRECT) and params["state"] == ["etat-de-test"]
    return params["code"][0], verifier


def test_full_login_refresh_and_logout_through_the_gateway():
    code, verifier = _code_from_login_page("logistics.demo")
    body = {"client_id": CLIENT, "code": code, "code_verifier": verifier, "redirect_uri": REDIRECT}
    first = httpx.post(f"{BASE}/token", json=body, timeout=20)
    assert first.status_code == 200 and first.headers["cache-control"] == "no-store", first.status_code
    tokens = first.json()
    assert tokens["expires_in"] == 900

    me = httpx.get(f"{BASE}/me", headers=auth(tokens["access_token"]), timeout=10).json()
    assert "logistics" in me["roles"] and me["client_id"] == CLIENT
    granted = [r["name"] for r in httpx.get(f"{BASE}/roles", headers=auth(tokens["access_token"]), timeout=10).json()["items"] if r["granted"]]
    assert granted == ["logistics"]
    # Le jeton obtenu par auth-service est accepté par un service métier : même émetteur, même audience.
    assert httpx.get("http://127.0.0.1:18081/v1/warehouses", headers=auth(tokens["access_token"]), timeout=10).status_code == 200

    renewed = httpx.post(f"{BASE}/refresh", json={"client_id": CLIENT, "refresh_token": tokens["refresh_token"]}, timeout=20)
    assert renewed.status_code == 200 and renewed.json()["refresh_token"] != tokens["refresh_token"]
    session = {"client_id": CLIENT, "refresh_token": renewed.json()["refresh_token"]}
    assert httpx.post(f"{BASE}/logout", json=session, timeout=20).status_code == 204
    assert httpx.post(f"{BASE}/logout", json=session, timeout=20).status_code == 204          # rejouable
    after = httpx.post(f"{BASE}/refresh", json=session, timeout=20)
    assert after.status_code == 400 and after.json()["code"] == "INVALID_GRANT"


def test_a_code_and_a_refresh_token_work_only_once():
    code, verifier = _code_from_login_page("sales.demo")
    body = {"client_id": CLIENT, "code": code, "code_verifier": verifier, "redirect_uri": REDIRECT}
    first = httpx.post(f"{BASE}/token", json=body, timeout=20)
    assert first.status_code == 200
    assert httpx.post(f"{BASE}/token", json=body, timeout=20).json()["code"] == "INVALID_GRANT"

    code, verifier = _code_from_login_page("sales.demo")
    tokens = httpx.post(f"{BASE}/token", json=body | {"code": code, "code_verifier": verifier}, timeout=20).json()
    renew = {"client_id": CLIENT, "refresh_token": tokens["refresh_token"]}
    assert httpx.post(f"{BASE}/refresh", json=renew, timeout=20).status_code == 200
    assert httpx.post(f"{BASE}/refresh", json=renew, timeout=20).status_code == 400


def test_only_the_five_login_paths_are_public():
    assert httpx.get(f"{BASE}/config", timeout=10).status_code == 200
    for path in ("me", "roles", "config/", "tokens", "anything"):
        assert httpx.get(f"{BASE}/{path}", timeout=10).status_code == 401, path

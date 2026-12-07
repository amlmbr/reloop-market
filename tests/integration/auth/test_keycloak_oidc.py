"""Keycloak réel : realm, clients, PKCE, refresh, logout, compte de service. Tokens émis par Keycloak, jamais simulés."""
import time

import httpx
import jwt
import pytest

import kc

PUBLIC_CLIENTS = ["reloop-customer-web", "reloop-admin-web"]  # reloop-customer-mobile : schéma d'URL natif, voir test dédié


def claims(token: str) -> dict:
    return jwt.decode(token, options={"verify_signature": False})  # lecture seule pour assertions ; la validation est testée ailleurs


def test_discovery_issuer_matches_configured_public_url():
    d = httpx.get(f"{kc.ISSUER}/.well-known/openid-configuration", timeout=10).json()
    assert d["issuer"] == kc.ISSUER
    assert "S256" in d["code_challenge_methods_supported"]


@pytest.mark.parametrize("client_id,user,role", [
    ("reloop-customer-web", "customer.a", "customer"), ("reloop-admin-web", "admin.demo", "admin"),
    ("reloop-admin-web", "catalog.demo", "catalog_manager"), ("reloop-admin-web", "analyst.demo", "analyst"),
    ("reloop-admin-web", "logistics.demo", "logistics"), ("reloop-admin-web", "sales.demo", "sales"),
])
def test_login_pkce_for_each_role(client_id, user, role):
    t = kc.login(client_id, user, kc.seed_password())
    c = claims(t.access_token)
    assert c["iss"] == kc.ISSUER and "reloop-api" in ([c["aud"]] if isinstance(c["aud"], str) else c["aud"])
    assert role in c["roles"] and c["typ"] == "Bearer" and c["azp"] == client_id
    assert c["sub"] and "email" not in c, "pas de donnée personnelle dans l'access token"
    assert c["exp"] - c["iat"] <= 900, "access token court (15 min)"


def test_demo_user_subject_is_stable_and_matches_seeded_id():
    t = kc.login("reloop-customer-web", "customer.a", kc.seed_password())
    assert claims(t.access_token)["sub"] == "00000000-0000-4000-8000-0000000000c1"


def test_wrong_password_is_refused():
    with pytest.raises(kc.LoginRefused):
        kc.login("reloop-customer-web", "customer.a", "mauvais-mot-de-passe-123")


def test_pkce_wrong_verifier_is_refused():
    with pytest.raises(kc.LoginRefused) as e:
        kc.login("reloop-customer-web", "customer.a", kc.seed_password(), wrong_verifier=True)
    assert e.value.error == "invalid_grant"


def test_authorization_request_without_pkce_is_refused():
    r = httpx.get(kc.authorize_url("reloop-customer-web"), follow_redirects=False, timeout=20)
    assert r.status_code in (302, 303) and "error=invalid_request" in r.headers["location"]


def test_pkce_plain_method_is_refused():
    r = httpx.get(kc.authorize_url("reloop-customer-web", challenge="abc", method="plain"), follow_redirects=False, timeout=20)
    assert "error=" in r.headers.get("location", "") or r.status_code == 400


def test_unregistered_redirect_uri_is_refused_without_redirecting():
    r = httpx.get(kc.authorize_url("reloop-customer-web", redirect_uri="http://evil.example/cb", challenge="x" * 43), follow_redirects=False, timeout=20)
    assert r.status_code == 400, "Keycloak ne redirige jamais vers une URI non enregistrée"


def test_implicit_flow_is_disabled():
    r = httpx.get(kc.authorize_url("reloop-customer-web", response_type="token"), follow_redirects=False, timeout=20)
    assert "error=" in r.headers.get("location", "") or r.status_code == 400


@pytest.mark.parametrize("client_id", ["reloop-customer-web", "reloop-admin-web", "reloop-customer-mobile", "reloop-orders-service"])
def test_password_grant_is_disabled_on_every_client(client_id):
    r = httpx.post(f"{kc.OIDC}/token", data={"grant_type": "password", "client_id": client_id, "username": "customer.a",
                                             "password": kc.seed_password()}, timeout=20)
    assert r.status_code in (400, 401) and "access_token" not in r.json()


def test_login_cancelled_or_not_authenticated_returns_error_to_client():
    """prompt=none sans session : Keycloak renvoie login_required au client (parcours annulé / non connecté)."""
    r = httpx.get(kc.authorize_url("reloop-customer-web", challenge="x" * 43, extra={"prompt": "none"}), follow_redirects=False, timeout=20)
    assert r.status_code in (302, 303) and "error=login_required" in r.headers["location"]


def test_public_clients_have_no_secret_and_redirects_are_explicit():
    admin = kc.Admin()
    for cid in ["reloop-customer-web", "reloop-admin-web", "reloop-customer-mobile"]:
        rep = admin.client(cid)
        assert rep["publicClient"] and not rep.get("secret")
        assert rep["attributes"]["pkce.code.challenge.method"] == "S256"
        assert not rep["implicitFlowEnabled"] and not rep["directAccessGrantsEnabled"]
        assert all("*" not in u for u in rep["redirectUris"]), "pas de joker dans les redirect URIs"
        assert all(w != "*" for w in rep["webOrigins"])


def test_self_registration_gives_only_customer_role():
    admin = kc.Admin()
    default = {r["name"] for r in httpx.get(f"{kc.BASE}/admin/realms/reloop/roles/default-roles-reloop/composites", headers=admin.h, timeout=20).json()}
    assert "customer" in default and not (default & {"admin", "catalog_manager", "analyst", "logistics", "sales", "service_account"})


def test_admin_role_has_no_realm_management_privileges():
    admin = kc.Admin()
    comps = httpx.get(f"{kc.BASE}/admin/realms/reloop/roles/admin/composites", headers=admin.h, timeout=20).json()
    assert comps == []


def test_refresh_rotates_and_old_refresh_token_is_rejected():
    t = kc.login("reloop-customer-web", "customer.a", kc.seed_password())
    r1 = kc.refresh("reloop-customer-web", t.refresh_token)
    assert r1.status_code == 200 and r1.json()["refresh_token"] != t.refresh_token
    reuse = kc.refresh("reloop-customer-web", t.refresh_token)
    assert reuse.status_code == 400, "un refresh token déjà utilisé doit être refusé (rotation)"


def test_logout_invalidates_the_session_refresh():
    t = kc.login("reloop-customer-web", "customer.b", kc.seed_password())
    out = kc.logout("reloop-customer-web", t)
    assert out.status_code in (200, 302, 303)
    assert kc.refresh("reloop-customer-web", t.refresh_token).status_code == 400


def test_service_account_token_is_technical_and_limited():
    c = claims(kc.service_token()["access_token"])
    assert c["roles"] == ["service_account"] and c.get("azp") == "reloop-orders-service"
    assert "admin" not in c["roles"] and "realm_access" not in c or "admin" not in c["realm_access"]["roles"]


def test_service_account_cannot_log_in_interactively():
    with pytest.raises(kc.LoginRefused):
        kc.login("reloop-admin-web", "service-account-reloop-orders-service", kc.seed_password())


def test_mobile_client_uses_native_scheme_redirect_only():
    r = httpx.get(kc.authorize_url("reloop-customer-mobile", challenge="x" * 43), follow_redirects=False, timeout=20)
    assert r.status_code == 200, "le client mobile accepte le schéma d'URL enregistré (page de connexion servie)"
    r = httpx.get(kc.authorize_url("reloop-customer-mobile", redirect_uri="exp://192.168.1.2:8081", challenge="x" * 43), follow_redirects=False, timeout=20)
    assert r.status_code == 400


def test_login_theme_is_reloop():
    page = httpx.get(kc.authorize_url("reloop-customer-web", challenge="x" * 43), timeout=20).text
    assert "reloop.css" in page


def keycloak_clock_offset() -> float:
    """Écart (horloge de Keycloak − horloge de l'hôte), en secondes, à ±0,6 s près.
    `exp` est fixé par l'horloge de la VM Docker qui héberge Keycloak, pas par celle de Windows ; les deux diffèrent de plusieurs secondes sur ce poste
    (mesuré : +1,85 s ; voir docs/evidence/migration-nginx-20261120/08-diagnostic-horloge-expiration.txt). Keycloak n'envoie pas d'en-tête `Date` :
    on lit `iat` de jetons émis par un appel rapide (client credentials), tronqué à la seconde, puis on le compare à l'heure de l'hôte au même instant."""
    samples = []
    for _ in range(5):
        t0 = time.time()
        tok = kc.service_token()["access_token"]
        t1 = time.time()
        samples.append(claims(tok)["iat"] + 0.5 - (t0 + t1) / 2)  # iat est tronqué : l'heure réelle est dans [iat, iat+1[
        time.sleep(0.23)
    samples.sort()
    return samples[len(samples) // 2]


def test_access_token_actually_expires():
    """Un jeton valide est accepté par Keycloak, puis le MÊME jeton, devenu expiré pour l'horloge de Keycloak, est refusé.
    L'attente se règle sur l'horloge qui a fixé `exp` (celle de Keycloak), et non sur `time.sleep` de l'hôte."""
    admin = kc.Admin()
    userinfo = f"{kc.ISSUER}/protocol/openid-connect/userinfo"
    try:
        admin.set_client_access_lifespan("reloop-customer-web", 12)
        t = kc.login("reloop-customer-web", "customer.a", kc.seed_password())
        c = claims(t.access_token)
        assert c["exp"] - c["iat"] <= 12
        bearer = {"Authorization": f"Bearer {t.access_token}"}
        assert httpx.get(userinfo, headers=bearer, timeout=10).status_code == 200, "jeton valide : accepté"
        offset = keycloak_clock_offset()
        wait = c["exp"] + 1.5 - (time.time() + offset)
        assert wait < 30, f"durée d'attente anormale ({wait:.1f} s) : écart d'horloge {offset:+.2f} s"
        if wait > 0:
            time.sleep(wait)
        now_keycloak = time.time() + offset
        assert c["exp"] < now_keycloak, "exp est dépassé pour l'horloge de Keycloak"
        assert httpx.get(userinfo, headers=bearer, timeout=10).status_code == 401, "le même jeton, expiré : refusé par Keycloak"
        with pytest.raises(jwt.ExpiredSignatureError):  # contrôle de la bibliothèque, en tenant compte de l'écart d'horloge mesuré (leeway négatif = horloge de Keycloak)
            jwt.decode(t.access_token, options={"verify_signature": False, "verify_exp": True}, leeway=-offset)
    finally:
        admin.set_client_access_lifespan("reloop-customer-web", None)

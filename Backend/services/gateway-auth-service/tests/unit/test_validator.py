"""Tests UNITAIRES du validateur de jetons (clé RSA locale, JWKS simulé) : chaque contrôle rejette ce qu'il doit rejeter, avec le bon motif.
Les jetons réels Keycloak et le comportement derrière NGINX sont testés dans tests/integration/gateway."""
import base64
import json
import time

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.exceptions import AuthError, ValidatorUnavailable
from app.main import create_app
from app.security import JwksCache, TokenValidator

ISS, AUD = "http://localhost:18080/realms/reloop", "reloop-api"
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER = rsa.generate_private_key(public_exponent=65537, key_size=2048)
NEW = rsa.generate_private_key(public_exponent=65537, key_size=2048)


def jwk(key, kid):
    d = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key()))
    return {**d, "kid": kid, "use": "sig", "alg": "RS256"}


def make(over=None, key=KEY, alg="RS256", kid="k1"):
    now = int(time.time())
    claims = {"iss": ISS, "aud": AUD, "sub": "user-1", "exp": now + 300, "iat": now, "typ": "Bearer", "roles": ["analyst", "inconnu"], "azp": "reloop-admin-web"}
    claims.update(over or {})
    for k in [k for k, v in claims.items() if v is None]:
        del claims[k]
    return jwt.encode(claims, key, algorithm=alg, headers={"kid": kid})


class Clock:
    t = 0.0

    def __call__(self):
        return self.t


@pytest.fixture()
def keys():
    return JwksCache(fetch=lambda: {"keys": [jwk(KEY, "k1")]}, ttl=300, min_refresh=10, clock=Clock())


@pytest.fixture()
def validator(keys):
    return TokenValidator(ISS, AUD, ["RS256"], keys, leeway=0)


def test_valid_token_gives_a_principal_with_only_known_roles(validator):
    p = validator.validate(make())
    assert p.subject == "user-1" and p.roles == frozenset({"analyst"}) and p.client_id == "reloop-admin-web"


@pytest.mark.parametrize("reason,token", [
    ("expired", lambda: make({"exp": int(time.time()) - 10})),
    ("not_yet_valid", lambda: make({"nbf": int(time.time()) + 600})),
    ("signature", lambda: make(key=OTHER)),
    ("issuer", lambda: make({"iss": "http://evil.example/realms/reloop"})),
    ("audience", lambda: make({"aud": "autre-api"})),
    ("claims", lambda: make({"aud": None})),
    ("claims", lambda: make({"sub": None})),
    ("claims", lambda: make({"exp": None})),
    ("token_type", lambda: make({"typ": "ID"})),
    ("missing", lambda: ""),
    ("malformed", lambda: "abc.def"),
    ("unknown_key", lambda: make(kid="inconnu")),
])
def test_invalid_tokens_are_rejected_with_a_reason(validator, reason, token):
    with pytest.raises(AuthError) as e:
        validator.validate(token())
    assert e.value.reason == reason


def test_alg_none_and_hs256_confusion_are_rejected(validator):
    b64 = lambda d: base64.urlsafe_b64encode(json.dumps(d).encode()).rstrip(b"=").decode()
    none = f"{b64({'alg': 'none', 'typ': 'JWT', 'kid': 'k1'})}.{b64({'iss': ISS, 'aud': AUD, 'sub': 'x', 'exp': int(time.time()) + 100, 'roles': ['admin']})}."
    with pytest.raises(AuthError) as e:
        validator.validate(none)
    assert e.value.reason == "algorithm"
    import hashlib, hmac
    pub = KEY.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
    signing_input = f"{b64({'alg': 'HS256', 'typ': 'JWT', 'kid': 'k1'})}.{b64({'iss': ISS, 'aud': AUD, 'sub': 'x', 'exp': int(time.time()) + 100})}"
    sig = base64.urlsafe_b64encode(hmac.new(pub, signing_input.encode(), hashlib.sha256).digest()).rstrip(b"=").decode()
    forged = f"{signing_input}.{sig}"  # confusion d'algorithme : HS256 signé avec la clé publique comme secret (PyJWT refuse de le fabriquer, on le fait à la main)
    with pytest.raises(AuthError) as e:
        validator.validate(forged)
    assert e.value.reason == "algorithm"


def test_symmetric_algorithms_cannot_be_enabled(keys):
    for algs in (["none"], ["HS256"], ["RS256", "HS512"]):
        with pytest.raises(ValueError):
            TokenValidator(ISS, AUD, algs, keys)


def test_key_rotation_reloads_once_per_interval_and_throttles_unknown_kids():
    clock, calls = Clock(), []
    docs = [{"keys": [jwk(KEY, "k1")]}, {"keys": [jwk(KEY, "k1"), jwk(NEW, "k2")]}]

    def fetch():
        calls.append(clock.t)
        return docs[min(len(calls) - 1, 1)]

    cache = JwksCache(fetch=fetch, ttl=300, min_refresh=10, clock=clock)
    v = TokenValidator(ISS, AUD, ["RS256"], cache, leeway=0)
    v.validate(make())
    assert len(calls) == 1
    clock.t = 1                       # kid inconnu trop tôt après le dernier chargement : aucun rechargement
    with pytest.raises(AuthError):
        v.validate(make(key=NEW, kid="k2"))
    assert len(calls) == 1
    clock.t = 11                      # intervalle écoulé : un seul rechargement, la nouvelle clé est connue
    assert v.validate(make(key=NEW, kid="k2")).subject == "user-1"
    assert len(calls) == 2
    for _ in range(5):                # une rafale de kid inconnus ne multiplie pas les appels à Keycloak
        with pytest.raises(AuthError):
            v.validate(make(kid="zzz"))
    assert len(calls) == 2


def test_jwks_unreachable_fails_closed_then_recovers():
    state = {"up": False}

    def fetch():
        if not state["up"]:
            raise ConnectionError("keycloak injoignable")
        return {"keys": [jwk(KEY, "k1")]}

    clock = Clock()
    v = TokenValidator(ISS, AUD, ["RS256"], JwksCache(fetch=fetch, ttl=300, min_refresh=10, clock=clock), leeway=0)
    with pytest.raises(ValidatorUnavailable):
        v.validate(make())
    state["up"] = True
    assert v.validate(make()).subject == "user-1"
    state["up"] = False
    clock.t = 100                     # clés encore dans leur durée de vie : la validation continue
    assert v.validate(make()).subject == "user-1"
    clock.t = 400                     # durée de vie dépassée et Keycloak toujours absent : échec fermé
    with pytest.raises(ValidatorUnavailable):
        v.validate(make())


# ---- point d'entrée /validate (ce que NGINX consomme) ---------------------------------------------------------------------------
@pytest.fixture()
def client(keys):
    return TestClient(create_app(Settings(issuer=ISS, audience=AUD, leeway_seconds=0), keys))


def test_validate_204_carries_the_verified_identity(client):
    r = client.get("/validate", headers={"Authorization": "Bearer " + make({"roles": ["admin", "sales"]})})
    assert r.status_code == 204 and r.headers["x-auth-sub"] == "user-1" and r.headers["x-auth-roles"] == "admin,sales" and r.headers["x-auth-client"] == "reloop-admin-web"


def test_validate_401_without_token_announces_no_error_code(client):
    r = client.get("/validate")
    assert r.status_code == 401 and r.headers["www-authenticate"] == 'Bearer realm="reloop"' and r.headers["x-auth-reason"] == "missing"
    assert client.get("/validate", headers={"Authorization": "Basic abc"}).status_code == 401


def test_validate_401_for_an_expired_token_names_invalid_token(client):
    r = client.get("/validate", headers={"Authorization": "Bearer " + make({"exp": int(time.time()) - 5})})
    assert r.status_code == 401 and 'error="invalid_token"' in r.headers["www-authenticate"] and r.headers["x-auth-reason"] == "expired"


def test_validate_503_when_keys_cannot_be_loaded():
    def boom():
        raise ConnectionError("x")
    c = TestClient(create_app(Settings(issuer=ISS, audience=AUD), JwksCache(fetch=boom)))
    r = c.get("/validate", headers={"Authorization": "Bearer " + make()})
    assert r.status_code == 503 and r.headers["x-auth-reason"] == "jwks_unavailable"


def test_logs_never_contain_the_token_or_the_query_string(client, caplog):
    token = make({"exp": int(time.time()) - 5})
    with caplog.at_level("WARNING", logger="reloop.gateway.auth"):
        client.get("/validate", headers={"Authorization": "Bearer " + token, "X-Original-URI": "/v1/orders?secret=abc", "X-Original-Method": "GET"})
    text = " ".join(f"{r.getMessage()} {r.__dict__}" for r in caplog.records)
    assert token not in text and token.split(".")[1] not in text and "secret=abc" not in text and "/v1/orders" in text


def test_health_and_metrics_expose_state_and_counters(client):
    assert client.get("/health/live").json() == {"status": "UP"}
    assert client.get("/health/ready").json()["status"] == "UP"
    client.get("/validate")
    assert "gwauth_decisions_total" in client.get("/metrics").text

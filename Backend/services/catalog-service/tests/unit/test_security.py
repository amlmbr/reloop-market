"""Tests UNITAIRES de la validation de jetons (jetons simulés, clé RSA locale). Les jetons réels Keycloak sont testés
dans tests/integration/auth. Ici on prouve que chaque contrôle rejette bien ce qu'il doit rejeter."""
import base64
import json
import time

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from app.security import AuthError, TokenValidator

ISS, AUD = "http://localhost:18080/realms/reloop", "reloop-api"
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)


def make(claims_over=None, key=KEY, alg="RS256", headers=None):
    now = int(time.time())
    claims = {"iss": ISS, "aud": AUD, "sub": "user-1", "exp": now + 300, "iat": now, "typ": "Bearer",
              "preferred_username": "demo", "roles": ["analyst"], "azp": "reloop-admin-web"}
    claims.update(claims_over or {})
    for k in [k for k, v in claims.items() if v is None]:
        del claims[k]
    return jwt.encode(claims, key, algorithm=alg, headers={"kid": "k1", **(headers or {})})


@pytest.fixture()
def validator():
    return TokenValidator(ISS, AUD, ["RS256"], leeway=0, key_resolver=lambda token: KEY.public_key())


def test_valid_token_builds_principal(validator):
    p = validator.validate(make())
    assert p.subject == "user-1" and p.roles == frozenset({"analyst"}) and p.client_id == "reloop-admin-web"


def test_unknown_roles_are_dropped(validator):
    p = validator.validate(make({"roles": ["analyst", "superuser", "realm-admin"]}))
    assert p.roles == frozenset({"analyst"})


@pytest.mark.parametrize("label,token", [
    ("expiré", lambda: make({"exp": int(time.time()) - 10})),
    ("signature d'une autre clé", lambda: make(key=OTHER_KEY)),
    ("issuer incorrect", lambda: make({"iss": "http://evil.example/realms/reloop"})),
    ("audience incorrecte", lambda: make({"aud": "autre-api"})),
    ("audience absente", lambda: make({"aud": None})),
    ("sub absent", lambda: make({"sub": None})),
    ("exp absent", lambda: make({"exp": None})),
    ("ID token (typ=ID)", lambda: make({"typ": "ID"})),
    ("absent", lambda: ""),
    ("pas un JWT", lambda: "abc.def"),
])
def test_invalid_tokens_are_rejected(validator, label, token):
    with pytest.raises(AuthError):
        validator.validate(token())


def test_alg_none_is_rejected(validator):
    b64 = lambda d: base64.urlsafe_b64encode(json.dumps(d).encode()).rstrip(b"=").decode()
    token = f"{b64({'alg': 'none', 'typ': 'JWT'})}.{b64({'iss': ISS, 'aud': AUD, 'sub': 'x', 'exp': int(time.time()) + 100, 'roles': ['admin']})}."
    with pytest.raises(AuthError):
        validator.validate(token)


def test_hs256_forged_with_public_key_is_rejected(validator):
    """Attaque par confusion d'algorithme : HS256 signé avec la clé publique comme secret."""
    from cryptography.hazmat.primitives import serialization
    pub_pem = KEY.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
    forged = jwt.encode({"iss": ISS, "aud": AUD, "sub": "x", "exp": int(time.time()) + 100, "roles": ["admin"]},
                        pub_pem, algorithm="HS256", headers={"kid": "k1"}) if False else None
    # PyJWT refuse de signer en HS256 avec une clé PEM asymétrique : on forge à la main comme un attaquant.
    import hashlib, hmac
    b64 = lambda b: base64.urlsafe_b64encode(b).rstrip(b"=").decode()
    head = b64(json.dumps({"alg": "HS256", "typ": "JWT", "kid": "k1"}).encode())
    body = b64(json.dumps({"iss": ISS, "aud": AUD, "sub": "x", "exp": int(time.time()) + 100, "roles": ["admin"]}).encode())
    sig = b64(hmac.new(pub_pem, f"{head}.{body}".encode(), hashlib.sha256).digest())
    with pytest.raises(AuthError):
        validator.validate(f"{head}.{body}.{sig}")


def test_symmetric_or_none_algorithms_cannot_be_configured():
    for algs in (["HS256"], ["none"], ["RS256", "HS512"]):
        with pytest.raises(ValueError):
            TokenValidator(ISS, AUD, algs, key_resolver=lambda t: None)


def test_unreachable_jwks_fails_closed():
    def boom(token):
        raise ConnectionError("jwks down")
    v = TokenValidator(ISS, AUD, ["RS256"], key_resolver=boom)
    with pytest.raises(AuthError, match="impossible"):
        v.validate(make())

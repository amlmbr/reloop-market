"""Validation des access tokens Keycloak (OIDC) : signature via JWKS, algorithme, issuer, audience, expiration.

Décoder un JWT sans vérifier sa signature ne suffit pas : on utilise PyJWT avec les clés publiques du realm
(JWKS mis en cache, rotation prise en charge : un `kid` inconnu déclenche un rechargement). Aucune clé privée ici.
Aucun en-tête X-User / X-Roles n'est jamais lu : l'identité vient uniquement du jeton validé.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Callable

import jwt
from jwt import PyJWKClient

log = logging.getLogger("reloop.security")

INTERNAL_ROLES = frozenset({"admin", "catalog_manager", "analyst", "logistics", "sales", "service_account"})
KNOWN_ROLES = INTERNAL_ROLES | {"customer"}


class AuthError(Exception):
    """Jeton absent ou invalide -> HTTP 401."""


@dataclass(frozen=True)
class Principal:
    subject: str
    roles: frozenset[str]
    username: str | None = None
    client_id: str | None = None
    claims: dict = field(default_factory=dict, repr=False, compare=False)

    def has_any(self, *roles: str) -> bool:
        return bool(self.roles & set(roles))

    @property
    def is_internal(self) -> bool:
        return bool(self.roles & INTERNAL_ROLES)


KeyResolver = Callable[[str], object]


class TokenValidator:
    def __init__(self, issuer: str, audience: str, algorithms: list[str], leeway: int = 5,
                 jwks_url: str | None = None, key_resolver: KeyResolver | None = None):
        if "none" in [a.lower() for a in algorithms] or any(a.upper().startswith("HS") for a in algorithms):
            raise ValueError("algorithmes symétriques ou 'none' interdits pour un Resource Server")
        self.issuer, self.audience, self.algorithms, self.leeway = issuer, audience, algorithms, leeway
        if key_resolver is not None:
            self._resolve = key_resolver
        elif jwks_url:
            client = PyJWKClient(jwks_url, cache_keys=True, lifespan=300, timeout=5)
            self._resolve = lambda token: client.get_signing_key_from_jwt(token).key
        else:
            raise ValueError("jwks_url ou key_resolver requis")

    def validate(self, token: str) -> Principal:
        if not token:
            raise AuthError("jeton absent")
        try:
            header = jwt.get_unverified_header(token)
            if header.get("alg") not in self.algorithms:
                raise AuthError("algorithme non autorisé")
            key = self._resolve(token)
            claims = jwt.decode(token, key=key, algorithms=self.algorithms, audience=self.audience, issuer=self.issuer,
                                leeway=self.leeway, options={"require": ["exp", "iss", "aud", "sub"]})
        except AuthError:
            raise
        except jwt.ExpiredSignatureError as e:
            raise AuthError("jeton expiré") from e
        except jwt.PyJWTError as e:
            raise AuthError(f"jeton invalide ({type(e).__name__})") from e
        except Exception as e:  # JWKS injoignable : on refuse (fail closed), sans divulguer le détail au client
            log.error("validation impossible : %s", type(e).__name__)
            raise AuthError("validation du jeton impossible") from e
        if claims.get("typ") not in (None, "Bearer"):  # un ID token (typ=ID) ne sert jamais à appeler une API
            raise AuthError("type de jeton non accepté")
        roles = frozenset(r for r in claims.get("roles", []) if r in KNOWN_ROLES)
        return Principal(subject=claims["sub"], roles=roles, username=claims.get("preferred_username"),
                         client_id=claims.get("azp"), claims=claims)

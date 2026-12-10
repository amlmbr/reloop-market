"""Validation des access tokens Keycloak : signature (JWKS), algorithme, expiration, nbf, issuer, audience, type Bearer.

Même contrat que la validation Java partagée (reloop-common : RS256, issuer, audience `reloop-api`, typ Bearer) et que celle du
catalog-service. Ce validateur ne décide d'AUCUN droit : il établit seulement qu'un jeton est authentique et en cours de validité.
Les rôles sont lus pour information (journaux, en-tête interne), jamais pour autoriser une action : les services métier le font.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import jwt

from ..exceptions import AuthError, ValidatorUnavailable
from .jwks import JwksCache

KNOWN_ROLES = frozenset({"admin", "catalog_manager", "analyst", "logistics", "sales", "service_account", "customer", "courier"})


@dataclass(frozen=True)
class Principal:
    subject: str
    roles: frozenset[str]
    client_id: str | None = None
    claims: dict = field(default_factory=dict, repr=False, compare=False)


class TokenValidator:
    def __init__(self, issuer: str, audience: str, algorithms: list[str], keys: JwksCache, leeway: int = 5):
        if "none" in [a.lower() for a in algorithms] or any(a.upper().startswith("HS") for a in algorithms):
            raise ValueError("algorithmes symétriques ou 'none' interdits pour un Resource Server")
        self.issuer, self.audience, self.algorithms, self.keys, self.leeway = issuer, audience, algorithms, keys, leeway

    def validate(self, token: str) -> Principal:
        if not token:
            raise AuthError("missing", "jeton absent")
        try:
            header = jwt.get_unverified_header(token)
        except jwt.PyJWTError as e:
            raise AuthError("malformed", "jeton illisible") from e
        if header.get("alg") not in self.algorithms:
            raise AuthError("algorithm", "algorithme non autorisé")
        key = self.keys.key_for(header.get("kid"))  # AuthError(unknown_key) ou ValidatorUnavailable
        try:
            claims = jwt.decode(token, key=key, algorithms=self.algorithms, audience=self.audience, issuer=self.issuer, leeway=self.leeway,
                                options={"require": ["exp", "iss", "aud", "sub"]})
        except jwt.ExpiredSignatureError as e:
            raise AuthError("expired", "jeton expiré") from e
        except jwt.ImmatureSignatureError as e:
            raise AuthError("not_yet_valid", "jeton pas encore valide") from e
        except jwt.InvalidSignatureError as e:
            raise AuthError("signature", "signature invalide") from e
        except jwt.InvalidIssuerError as e:
            raise AuthError("issuer", "émetteur incorrect") from e
        except jwt.InvalidAudienceError as e:
            raise AuthError("audience", "audience incorrecte") from e
        except jwt.MissingRequiredClaimError as e:
            raise AuthError("claims", "revendication obligatoire absente") from e
        except jwt.PyJWTError as e:
            raise AuthError("invalid", "jeton invalide") from e
        if claims.get("typ") not in (None, "Bearer"):  # un ID token ne sert jamais à appeler une API
            raise AuthError("token_type", "type de jeton non accepté")
        roles = frozenset(r for r in claims.get("roles", []) if r in KNOWN_ROLES)
        return Principal(subject=claims["sub"], roles=roles, client_id=claims.get("azp"), claims=claims)


__all__ = ["KNOWN_ROLES", "Principal", "TokenValidator", "AuthError", "ValidatorUnavailable"]

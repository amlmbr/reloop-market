"""Configuration du gateway-auth-service (variables d'environnement GWAUTH_*). Aucun secret : seules des clés publiques sont lues."""
from __future__ import annotations

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="GWAUTH_", env_file=None, extra="ignore")

    # `issuer` = URL PUBLIQUE du realm (valeur du claim iss) ; `jwks_url` = adresse interne de Keycloak dans le réseau Docker.
    issuer: str = "http://localhost:18080/realms/reloop"
    jwks_url: str = "http://127.0.0.1:18080/realms/reloop/protocol/openid-connect/certs"
    audience: str = "reloop-api"
    allowed_algorithms: list[str] = ["RS256"]
    leeway_seconds: int = 5          # tolérance d'horloge (exp, nbf)
    jwks_ttl_seconds: int = 300      # durée de vie des clés en cache
    jwks_min_refresh_seconds: int = 10   # un kid inconnu ne déclenche pas plus d'un rechargement par intervalle (anti-déni de service)
    jwks_timeout_seconds: float = 3.0
    realm_label: str = "reloop"      # realm de l'en-tête WWW-Authenticate


@lru_cache
def get_settings() -> Settings:
    return Settings()

"""Configuration d'auth-service (variables AUTH_*). Aucun secret : les clients utilisés sont PUBLICS (PKCE), Keycloak garde les mots de passe."""
from __future__ import annotations

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="AUTH_", env_file=None, extra="ignore")

    # `public_url` : adresse de Keycloak vue par le NAVIGATEUR (elle forme le claim iss) ; `internal_url` : vue depuis le réseau Docker.
    public_url: str = "http://localhost:18080"
    internal_url: str = "http://127.0.0.1:18080"
    realm: str = "reloop"
    audience: str = "reloop-api"
    allowed_algorithms: list[str] = ["RS256"]
    leeway_seconds: int = 5
    jwks_ttl_seconds: int = 300
    jwks_min_refresh_seconds: int = 10
    keycloak_timeout_seconds: float = 5.0
    # Clients publics acceptés et leur unique adresse de retour (mêmes valeurs que le realm versionné).
    clients: dict[str, str] = {
        "reloop-customer-web": "http://localhost:8081/auth/callback",
        "reloop-admin-web": "http://localhost:8082/auth/callback",
        "reloop-customer-mobile": "reloopcustomer://auth/callback",
    }

    @property
    def issuer(self) -> str:
        return f"{self.public_url.rstrip('/')}/realms/{self.realm}"

    @property
    def internal_oidc(self) -> str:
        return f"{self.internal_url.rstrip('/')}/realms/{self.realm}/protocol/openid-connect"


@lru_cache
def get_settings() -> Settings:
    return Settings()

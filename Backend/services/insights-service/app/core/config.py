"""Configuration d'insights-service (variables d'environnement ; aucun secret par défaut)."""
from __future__ import annotations

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="INSIGHTS_", env_file=None, extra="ignore")

    # PostgreSQL : le service utilise UNIQUEMENT le rôle insights_svc (SELECT sur le schéma analytics, rien d'autre).
    pg_host: str = "127.0.0.1"
    pg_port: int = 55432
    pg_user: str = "insights_svc"
    pg_password: str = Field(default="", repr=False)
    pg_db: str = "reloop"

    issuer: str = "http://localhost:18080/realms/reloop"
    jwks_url: str = "http://127.0.0.1:18080/realms/reloop/protocol/openid-connect/certs"
    audience: str = "reloop-api"
    allowed_algorithms: list[str] = ["RS256"]
    leeway_seconds: int = 5

    # Un pipeline qui n'a rien traité depuis ce délai est déclaré « en retard » (fraîcheur dégradée), jamais masqué.
    stale_after_seconds: int = 60
    max_range_days: int = 31


@lru_cache
def get_settings() -> Settings:
    return Settings()

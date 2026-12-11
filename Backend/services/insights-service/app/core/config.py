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

    # Notifications (ADR-033). `capture` : tout part vers le serveur de capture SMTP (Mailpit), jamais vers une vraie adresse. `smtp` : transport réel, ACTIVÉ SEULEMENT
    # avec un serveur et des destinataires effectivement fournis ; les adresses de démonstration (is_synthetic) n'y sont jamais envoyées.
    notify_transport: str = "capture"
    smtp_host: str = "mailpit"
    smtp_port: int = 1025
    smtp_user: str = ""
    smtp_password: str = Field(default="", repr=False)
    smtp_starttls: bool = False
    smtp_from: str = "alertes@reloop.example"
    smtp_timeout_seconds: float = 8.0
    public_url: str = "http://localhost:8082"         # base des liens des e-mails (écran authentifié ; jamais de jeton dans l'adresse)
    worker_interval_seconds: float = 5.0
    metrics_port: int = 9110                 # mesures Prometheus du worker (réseau Compose seulement)
    max_attempts: int = 5
    reminders_max: int = 2


@lru_cache
def get_settings() -> Settings:
    return Settings()

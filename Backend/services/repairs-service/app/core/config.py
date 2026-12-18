"""Configuration de repairs-service (variables d'environnement ; aucun secret par défaut)."""
from __future__ import annotations

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="REPAIRS_", env_file=None, extra="ignore")

    # PostgreSQL : le service utilise UNIQUEMENT le rôle repairs_svc (schéma repairs).
    pg_host: str = "127.0.0.1"
    pg_port: int = 55432
    pg_user: str = "repairs_svc"
    pg_password: str = Field(default="", repr=False)
    pg_db: str = "reloop"

    # Jetons entrants (Keycloak) : issuer PUBLIC, clés JWKS via le réseau Compose.
    issuer: str = "http://localhost:18080/realms/reloop"
    jwks_url: str = "http://127.0.0.1:18080/realms/reloop/protocol/openid-connect/certs"
    audience: str = "reloop-api"
    allowed_algorithms: list[str] = ["RS256"]
    leeway_seconds: int = 5

    # Appels sortants : client confidentiel Keycloak (Client Credentials) — jamais le jeton de l'utilisateur.
    token_url: str = "http://127.0.0.1:18080/realms/reloop/protocol/openid-connect/token"
    client_id: str = "reloop-repairs-service"
    client_secret: str = Field(default="", repr=False)
    catalog_url: str = "http://127.0.0.1:8004/v1/catalog/graphql"
    inventory_url: str = "http://127.0.0.1:8002"
    orders_url: str = "http://127.0.0.1:8001"           # offres de vente croisée publiées
    inventory_grpc_target: str = "127.0.0.1:9090"     # lecture groupée des exemplaires (Backend/contracts/proto)
    inventory_grpc_deadline_seconds: float = 2.0
    inventory_grpc_ca: str | None = None               # certificat de l'autorité : présent = TLS
    inventory_grpc_cert: str | None = None             # certificat et clé de CE service : TLS mutuel
    inventory_grpc_key: str | None = None
    connect_timeout: float = 2.0
    read_timeout: float = 8.0

    auto_match_interval_seconds: int = 30    # 0 = surveillance désactivée (la correspondance reste possible à la demande)
    reservation_ttl_minutes: int = 4320      # un exemplaire accepté est retenu 3 jours puis rendu au stock
    max_page_size: int = 100

    # E-mail au réparateur contacté : serveur de CAPTURE par défaut (Mailpit) ; vide = aucun e-mail. Jamais de serveur réel sans décision de l'exploitant.
    smtp_host: str = ""
    smtp_port: int = 1025
    smtp_from: str = "reparations@reloop.example"


@lru_cache
def get_settings() -> Settings:
    return Settings()

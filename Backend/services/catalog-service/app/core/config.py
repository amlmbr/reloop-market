"""Configuration du catalog-service (variables d'environnement ; aucun secret par défaut)."""
from __future__ import annotations

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="CATALOG_", env_file=None, extra="ignore")

    # MongoDB : le service utilise UNIQUEMENT l'utilisateur limité catalog_svc.
    mongo_host: str = "127.0.0.1"
    mongo_port: int = 57017
    mongo_user: str = "catalog_svc"
    mongo_password: str = Field(default="", repr=False)
    mongo_db: str = "reloop_catalog"

    # Keycloak : `issuer` est l'URL PUBLIQUE (valeur du claim iss, jamais désactivée) ;
    # `jwks_url` peut pointer vers l'adresse interne (ex. http://keycloak:8080/...) selon l'endroit où tourne le service.
    issuer: str = "http://localhost:18080/realms/reloop"
    jwks_url: str = "http://127.0.0.1:18080/realms/reloop/protocol/openid-connect/certs"
    audience: str = "reloop-api"
    allowed_algorithms: list[str] = ["RS256"]
    leeway_seconds: int = 5

    # Vérification « référence déjà commandée » (orders-service). Non configurée => suppression refusée.
    orders_service_url: str | None = None

    # Disponibilité (champ GraphQL `availability`) : gRPC de stock-service. Non configurée => le champ répond « inconnu ».
    stock_grpc_target: str | None = None
    stock_grpc_ca: str | None = None      # certificat de l'autorité : présent = TLS
    stock_grpc_cert: str | None = None    # certificat et clé de CE service : TLS mutuel
    stock_grpc_key: str | None = None

    max_page_size: int = 100
    max_query_depth: int = 6
    enable_graphiql: bool = False


@lru_cache
def get_settings() -> Settings:
    return Settings()

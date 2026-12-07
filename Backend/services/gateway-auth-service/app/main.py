"""gateway-auth-service : valide le JWT Keycloak pour la sous-requête `auth_request` de NGINX (API gateway Open Source).

Responsabilité unique : « ce jeton est-il authentique, non expiré, émis par le bon issuer pour la bonne audience ? ».
Keycloak émet les jetons ; les services métier décident des droits sur l'action et sur l'objet."""
from __future__ import annotations

from fastapi import FastAPI

from .core.config import Settings, get_settings
from .core.logging_config import configure_logging
from .routers import health, validate
from .security import JwksCache, TokenValidator
from .services import ValidationService


def create_app(settings: Settings | None = None, keys: JwksCache | None = None) -> FastAPI:
    settings = settings or get_settings()
    keys = keys or JwksCache(settings.jwks_url, ttl=settings.jwks_ttl_seconds, min_refresh=settings.jwks_min_refresh_seconds, timeout=settings.jwks_timeout_seconds)
    app = FastAPI(title="ReLoop gateway-auth-service", version="1.0.0", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.settings, app.state.keys = settings, keys
    app.state.service = ValidationService(TokenValidator(settings.issuer, settings.audience, settings.allowed_algorithms, keys, settings.leeway_seconds))
    app.include_router(validate.router)
    app.include_router(health.router)
    return app


def app_factory() -> FastAPI:  # uvicorn --factory app.main:app_factory
    configure_logging()
    return create_app()

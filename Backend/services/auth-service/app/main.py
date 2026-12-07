"""auth-service : façade d'authentification devant Keycloak (connexion PKCE, jetons, déconnexion, profil, rôles).

Keycloak reste le seul à détenir les mots de passe et à signer les jetons ; les services métier décident des droits."""
from __future__ import annotations

import logging
import uuid

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from .clients import KeycloakClient
from .core.config import Settings, get_settings
from .core.logging_config import configure_logging
from .exceptions import AuthApiError, AuthError, ValidatorUnavailable
from .routers import auth, health
from .security import JwksCache, TokenValidator
from .services import AuthService

log = logging.getLogger("auth")


def create_app(settings: Settings | None = None, keys: JwksCache | None = None, keycloak: KeycloakClient | None = None) -> FastAPI:
    settings = settings or get_settings()
    keys = keys or JwksCache(f"{settings.internal_oidc}/certs", ttl=settings.jwks_ttl_seconds, min_refresh=settings.jwks_min_refresh_seconds,
                             timeout=settings.keycloak_timeout_seconds)
    keycloak = keycloak or KeycloakClient(settings.internal_oidc, settings.keycloak_timeout_seconds)
    app = FastAPI(title="ReLoop auth-service", version="1.0.0", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.keys = keys
    app.state.service = AuthService(settings, keycloak)
    app.state.validator = TokenValidator(settings.issuer, settings.audience, settings.allowed_algorithms, keys, settings.leeway_seconds)
    app.include_router(auth.router)
    app.include_router(health.router)

    def problem(request: Request, status: int, code: str, detail: str, headers: dict | None = None) -> JSONResponse:
        cid = request.headers.get("x-correlation-id") or str(uuid.uuid4())
        log.info("refus", extra={"event": code, "status": status, "path": request.url.path, "correlation_id": cid})
        return JSONResponse({"status": status, "code": code, "title": detail, "detail": detail, "correlation_id": cid}, status_code=status,
                            media_type="application/problem+json", headers={"X-Correlation-Id": cid, **(headers or {})})

    @app.exception_handler(AuthApiError)
    async def api_error(request: Request, e: AuthApiError):
        return problem(request, e.status, e.code, e.detail)

    @app.exception_handler(AuthError)
    async def refused(request: Request, e: AuthError):
        return problem(request, 401, "UNAUTHENTICATED", "authentification requise : jeton absent, expiré ou invalide",
                       {"WWW-Authenticate": 'Bearer realm="reloop"'})

    @app.exception_handler(ValidatorUnavailable)
    async def unavailable(request: Request, e: ValidatorUnavailable):
        return problem(request, 503, "AUTH_UNAVAILABLE", "la vérification d'identité est indisponible")

    @app.exception_handler(RequestValidationError)
    async def invalid(request: Request, e: RequestValidationError):
        # Les valeurs reçues (code, refresh token) ne sont jamais renvoyées : seuls les noms des champs refusés.
        fields = ", ".join(sorted({str(err["loc"][-1]) for err in e.errors()}))
        return problem(request, 422, "VALIDATION_ERROR", f"champs invalides : {fields}")

    return app


def app_factory() -> FastAPI:  # uvicorn --factory app.main:app_factory
    configure_logging()
    return create_app()

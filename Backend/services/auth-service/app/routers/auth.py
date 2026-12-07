"""/v1/auth : configuration, connexion (redirection Keycloak), jetons, déconnexion, profil et rôles."""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Header, Query, Request, Response
from fastapi.responses import RedirectResponse

from ..exceptions import AuthError
from ..schemas import CodeExchange, RefreshRequest, TokenResponse
from ..security import Principal
from ..services import ROLES, AuthService

router = APIRouter(prefix="/v1/auth")


def service(request: Request) -> AuthService:
    return request.app.state.service


def principal(request: Request, authorization: str | None = Header(default=None)) -> Principal:
    scheme, _, token = (authorization or "").partition(" ")
    if scheme.lower() != "bearer":
        raise AuthError("missing", "jeton absent")
    return request.app.state.validator.validate(token.strip())


@router.get("/config")
def config(svc: AuthService = Depends(service)) -> dict:
    return svc.configuration()


@router.get("/authorize", status_code=302, response_class=RedirectResponse)
def authorize(client_id: str = Query(max_length=100), redirect_uri: str = Query(max_length=500),
              state: str = Query(min_length=8, max_length=200), code_challenge: str = Query(min_length=43, max_length=128),
              svc: AuthService = Depends(service)):
    return RedirectResponse(svc.authorization_url(client_id, redirect_uri, state, code_challenge), status_code=302)


@router.post("/token", response_model=TokenResponse, response_model_exclude_none=True)
def token(body: CodeExchange, response: Response, svc: AuthService = Depends(service)) -> TokenResponse:
    response.headers["Cache-Control"] = "no-store"
    return svc.exchange(body)


@router.post("/refresh", response_model=TokenResponse, response_model_exclude_none=True)
def refresh(body: RefreshRequest, response: Response, svc: AuthService = Depends(service)) -> TokenResponse:
    response.headers["Cache-Control"] = "no-store"
    return svc.refresh(body)


@router.post("/logout", status_code=204)
def logout(body: RefreshRequest, svc: AuthService = Depends(service)) -> Response:
    svc.logout(body)
    return Response(status_code=204)


@router.get("/me")
def me(who: Principal = Depends(principal)) -> dict:
    return {"subject": who.subject, "roles": sorted(who.roles), "client_id": who.client_id,
            "expires_at": datetime.fromtimestamp(who.claims["exp"], timezone.utc).isoformat()}


@router.get("/roles")
def roles(who: Principal = Depends(principal)) -> dict:
    return {"items": [{"name": name, "description": text, "granted": name in who.roles} for name, text in ROLES.items()]}

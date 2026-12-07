"""Dépendance FastAPI d'authentification (401) et d'autorisation par rôle (403) ; chaque refus est journalisé sans le jeton."""
from __future__ import annotations

import logging
from typing import Callable

from fastapi import HTTPException, Request

from .tokens import AuthError, Principal, TokenValidator
from .viewer import Viewer

access_log = logging.getLogger("reloop.access")


def make_require(validator: TokenValidator) -> Callable[..., Callable]:
    def require(*roles: str) -> Callable:
        def dep(request: Request) -> Viewer:
            scheme, _, token = request.headers.get("authorization", "").partition(" ")
            cid = request.state.correlation_id
            if scheme.lower() != "bearer" or not token:
                access_log.warning("refus 401", extra={"event": "authn_denied", "reason": "jeton absent", "path": request.url.path, "correlation_id": cid})
                raise HTTPException(401, "authentification requise", headers={"WWW-Authenticate": "Bearer"})
            try:
                p: Principal = validator.validate(token.strip())
            except AuthError as e:
                access_log.warning("refus 401", extra={"event": "authn_denied", "reason": str(e), "path": request.url.path, "correlation_id": cid})
                raise HTTPException(401, "jeton invalide ou expiré", headers={"WWW-Authenticate": 'Bearer error="invalid_token"'}) from e
            if not p.has_any(*roles):
                access_log.warning("refus 403", extra={"event": "authz_denied", "sub": p.subject, "path": request.url.path, "correlation_id": cid})
                raise HTTPException(403, "droits insuffisants")
            return Viewer(p.subject, p.username or p.subject, p.roles)
        return dep
    return require

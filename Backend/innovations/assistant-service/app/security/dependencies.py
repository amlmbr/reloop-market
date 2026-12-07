"""Dépendance FastAPI d'authentification (401) et d'autorisation par rôle (403) ; chaque refus est journalisé sans le jeton.

Le jeton de l'utilisateur est conservé dans `Caller` : l'assistant agit avec LES DROITS DE L'UTILISATEUR (le jeton est rejoué vers la passerelle), il n'a aucun compte technique.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass

from fastapi import HTTPException, Request

from .tokens import AuthError, TokenValidator

access_log = logging.getLogger("reloop.access")


@dataclass(frozen=True)
class Caller:
    sub: str
    username: str
    roles: frozenset[str]
    token: str


def make_require(validator: TokenValidator):
    def require(*roles: str):
        def dep(request: Request) -> Caller:
            scheme, _, token = request.headers.get("authorization", "").partition(" ")
            cid = request.state.correlation_id
            if scheme.lower() != "bearer" or not token:
                access_log.warning("refus 401", extra={"event": "authn_denied", "reason": "jeton absent", "path": request.url.path, "correlation_id": cid})
                raise HTTPException(401, "authentification requise", headers={"WWW-Authenticate": "Bearer"})
            try:
                p = validator.validate(token.strip())
            except AuthError as e:
                access_log.warning("refus 401", extra={"event": "authn_denied", "reason": str(e), "path": request.url.path, "correlation_id": cid})
                raise HTTPException(401, "jeton invalide ou expiré", headers={"WWW-Authenticate": 'Bearer error="invalid_token"'}) from e
            if not p.has_any(*roles):
                access_log.warning("refus 403", extra={"event": "authz_denied", "sub": p.subject, "path": request.url.path, "correlation_id": cid})
                raise HTTPException(403, "droits insuffisants")
            return Caller(p.subject, p.username or p.subject, frozenset(p.roles), token.strip())
        return dep
    return require

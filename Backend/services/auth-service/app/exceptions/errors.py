"""Erreurs du validateur : un refus d'identité (401) se distingue d'une impossibilité de valider (503, échec fermé)."""
from __future__ import annotations


class AuthError(Exception):
    """Jeton absent ou invalide -> 401. `reason` est un code court destiné aux journaux et aux métriques (jamais le jeton)."""

    def __init__(self, reason: str, detail: str | None = None):
        super().__init__(detail or reason)
        self.reason = reason
        self.detail = detail or reason


class ValidatorUnavailable(Exception):
    """Les clés de signature ne peuvent pas être obtenues (Keycloak injoignable, JWKS illisible) -> 503, jamais « accepté »."""


class AuthApiError(Exception):
    """Erreur renvoyée par l'API au format Problem (status, code, title, detail, correlation_id)."""

    def __init__(self, status: int, code: str, detail: str):
        super().__init__(detail)
        self.status, self.code, self.detail = status, code, detail

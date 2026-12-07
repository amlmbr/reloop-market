"""Erreurs de repairs-service ; main.py les traduit en réponses Problem (404, 409, 503, ...)."""
from __future__ import annotations


class NotFound(Exception): ...


class Conflict(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code, self.message = code, message


class Upstream(Exception):
    """Service voisin injoignable, trop lent ou en erreur 5xx : l'état du résultat est INCONNU côté voisin."""


class Refused(Exception):
    """Refus métier d'un service voisin (par exemple 409 de stock-service) avec son code."""

    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message

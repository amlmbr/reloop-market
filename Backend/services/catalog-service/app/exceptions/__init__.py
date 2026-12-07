"""Erreurs du domaine du service (voir errors.py) ; les handlers les traduisent en réponses Problem."""
from .errors import Conflict, NotDeletable, NotFound, StockForbidden, StockUnavailable, ValidationFailure

__all__ = ["Conflict", "NotDeletable", "NotFound", "StockForbidden", "StockUnavailable", "ValidationFailure"]

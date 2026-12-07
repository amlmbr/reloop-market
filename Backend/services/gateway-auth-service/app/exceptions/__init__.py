"""Erreurs du validateur : AuthError (401) et ValidatorUnavailable (503, échec fermé)."""
from .errors import AuthError, ValidatorUnavailable

__all__ = ["AuthError", "ValidatorUnavailable"]

"""Erreurs : jeton refusé (AuthError, 401), validation impossible (ValidatorUnavailable, 503), erreur d'API au format Problem."""
from .errors import AuthApiError, AuthError, ValidatorUnavailable

__all__ = ["AuthApiError", "AuthError", "ValidatorUnavailable"]

"""Identité et droits : validation des jetons Keycloak (tokens.py) et dépendances FastAPI (dependencies.py)."""
from .tokens import INTERNAL_ROLES, KNOWN_ROLES, AuthError, Principal, TokenValidator

__all__ = ["INTERNAL_ROLES", "KNOWN_ROLES", "AuthError", "Principal", "TokenValidator"]

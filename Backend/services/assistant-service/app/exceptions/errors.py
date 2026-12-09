"""Erreurs d'assistant-service ; routers et handlers les traduisent en réponses Problem."""
from __future__ import annotations


class NotFound(Exception): ...


class Conflict(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code, self.message = code, message


class Forbidden(Exception):
    """Action interdite à CET utilisateur (propriété, séparation des rôles) : réponse 403 avec le motif."""


class ToolDenied(Exception):
    """Droit refusé par l'API métier (401/403/404 d'objet) : c'est une DONNÉE pour l'assistant, qui doit l'annoncer — jamais une raison de contourner."""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status, self.message = status, message


class ToolError(Exception):
    pass


class WriteInDoubt(Exception):
    """Écriture dont l'issue est INCONNUE (délai dépassé, connexion coupée, erreur 5xx) : l'effet a pu être appliqué. Il faut VÉRIFIER l'état côté service avant tout rejeu, jamais conclure à un échec."""


class ReceiptError(Exception):
    """Erreur de traitement d'une réception (document illisible, trop gros, référence incohérente, service de référence indisponible…) : portée telle quelle à l'appelant (HTTP selon `status`)."""

    def __init__(self, code: str, message: str, status: int = 422):
        super().__init__(message)
        self.code, self.message, self.status = code, message, status

"""Identifiant de corrélation de la requête en cours, lisible par les clients sortants (gRPC vers stock-service) sans le faire passer de fonction en fonction.

Posé par le middleware au début de chaque requête ; une valeur absente (tâche de fond) devient un identifiant neuf côté client."""
from __future__ import annotations

from contextvars import ContextVar

current_correlation_id: ContextVar[str | None] = ContextVar("current_correlation_id", default=None)

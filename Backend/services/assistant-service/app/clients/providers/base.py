"""Contrat commun des fournisseurs de génération (Azure/Foundry et local Ollama) : mêmes entrées, mêmes sorties, mêmes erreurs typées.

L'historique est PORTABLE : une liste de messages {role, content} où un message « assistant » peut porter `tool_calls` et un message « tool » porte le résultat d'un outil
(déjà autorisé et borné). Aucun format propre à un fournisseur ne fuit hors de son adaptateur : c'est ce qui permet de continuer sur l'autre chemin sans refaire une action.
Les erreurs distinguent ce qui justifie une bascule (indisponibilité) de ce qui l'interdit (refus de sécurité ou d'autorisation : aucun contournement par un autre modèle).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]


@dataclass
class ChatResult:
    text: str
    tool_calls: list[ToolCall]
    provider: str          # « azure » ou « local » : le fournisseur RÉELLEMENT utilisé
    model: str
    truncated: bool = False  # vrai si le fournisseur a arrêté la génération au plafond de jetons (done_reason / finish_reason = « length »)
    usage: dict[str, int | None] | None = None   # {"in", "out", "cached"} tels que RAPPORTÉS par le fournisseur ; None = non rapporté (on n'invente rien)


@dataclass
class Health:
    configured: bool
    ready: bool
    state: str             # NOT_CONFIGURED, READY, DEGRADED, UNREACHABLE, MODEL_MISSING, …
    detail: str = ""
    capabilities: dict[str, Any] = field(default_factory=dict)


class ProviderUnavailable(Exception):
    """Panne transitoire : bascule autorisée (timeout, réseau, 5xx, 429 après attente bornée)."""

    def __init__(self, kind: str, detail: str = "", retry_after: float | None = None):
        super().__init__(f"{kind}: {detail}")
        self.kind, self.detail, self.retry_after = kind, detail, retry_after


class ProviderRefused(Exception):
    """Refus d'authentification, d'autorisation ou de sécurité (401/403, filtre de contenu) : AUCUNE bascule, aucun contournement."""

    def __init__(self, kind: str, detail: str = ""):
        super().__init__(f"{kind}: {detail}")
        self.kind, self.detail = kind, detail


class ProviderNotConfigured(Exception):
    """Configuration absente ou incomplète : on le dit, on ne déclare rien d'opérationnel."""


class AllProvidersUnavailable(Exception):
    def __init__(self, causes: list[str]):
        super().__init__("aucun fournisseur d'IA disponible : " + " ; ".join(causes))
        self.causes = causes


class Provider(Protocol):
    name: str

    async def chat(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]], *, timeout: float | None = None) -> ChatResult: ...

    async def health(self) -> Health: ...

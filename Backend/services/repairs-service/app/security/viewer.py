"""Identité de l'appelant telle que la voit la couche métier (construite depuis le jeton validé, jamais depuis le corps d'une requête)."""
from __future__ import annotations

from dataclasses import dataclass

STAFF = frozenset({"admin", "sales", "logistics", "analyst"})
CAN_DECIDE = frozenset({"admin", "sales"})          # agir pour le compte d'un client (accepter, annuler, relancer)
CAN_COMPLETE = frozenset({"admin", "logistics"})


@dataclass(frozen=True)
class Viewer:
    sub: str
    username: str
    roles: frozenset[str]

    @property
    def is_staff(self) -> bool:
        return bool(self.roles & STAFF)

    @property
    def can_decide(self) -> bool:
        return bool(self.roles & CAN_DECIDE)

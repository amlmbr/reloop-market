"""Dépendances du service métier vers l'extérieur (ports). Aucune implémentation HTTP n'est branchée à ce jour : voir docs/architecture."""
from __future__ import annotations

from typing import Protocol


class ReferenceChecker(Protocol):
    async def is_product_ordered(self, product_id: int) -> bool:
        """Vrai si la référence figure dans une commande. Lève une exception si la vérification est impossible."""

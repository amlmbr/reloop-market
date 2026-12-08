"""Qui peut voir un dossier de réparation : la même règle pour les cas d'usage des réparations et pour les recommandations."""
from __future__ import annotations

import uuid

from ..exceptions import NotFound
from ..repositories.repair_repository import RepairRepository
from ..security.viewer import Viewer


def load_visible(repo: RepairRepository, c, rid: uuid.UUID, v: Viewer, lock: bool = False) -> dict:
    """Le dossier s'il est visible par l'appelant (le sien, ou tout dossier pour le personnel). 404 aussi pour « existe mais appartient à un
    autre » : pas de fuite d'existence."""
    row = repo.find_request(c, rid, lock)
    if row is None or not (v.is_staff or row["created_by"] == v.sub):
        raise NotFound()
    return row

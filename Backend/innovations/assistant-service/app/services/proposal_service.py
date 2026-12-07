"""Cycle de vie d'un brouillon d'achat (A9) : propriété, séparation des rôles, version + empreinte, couverture complète. Règles métier ; le SQL est dans le dépôt.

DRAFT → PENDING_APPROVAL → APPROVED → EXECUTING → COMPLETED (ou REJECTED, EXPIRED). Aucune écriture sans approbation ; l'exécution est SIMULÉE (aucun fournisseur réel).
"""
from __future__ import annotations

from ..core import metrics as M
from ..exceptions import Conflict, Forbidden, NotFound
from ..repositories.assistant_repository import Repository
from ..security.dependencies import Caller
from . import proposals as P


class ProposalService:
    def __init__(self, repo: Repository):
        self.repo = repo

    @staticmethod
    def _can_touch(row: dict, c: Caller) -> bool:
        return row["created_by"] == c.sub or "admin" in c.roles

    async def _load(self, pid: str) -> dict:
        row = await self.repo.get_proposal(pid)
        if row is None:
            raise NotFound()
        return row

    async def list(self) -> dict:
        return {"items": await self.repo.list_proposals()}

    async def get(self, pid: str) -> dict:
        row = await self._load(pid)
        return {**row, "events": await self.repo.proposal_events(pid)}

    async def submit(self, pid: str, c: Caller) -> dict:
        row = await self._load(pid)
        if not self._can_touch(row, c):
            raise Forbidden("seul le créateur ou un administrateur peut soumettre ce brouillon")
        incomplete = P.incomplete_dossiers(row["content"] or {})
        if incomplete:
            raise Conflict("INCOMPLETE_COVERAGE", f"ce brouillon ne couvre plus toutes les pièces à acheter de {len(incomplete)} dossier(s) ({', '.join(d[:8] for d in incomplete[:3])}) : ne le soumettez pas tel quel, recréez-le")
        out = await self.repo.transition(pid, c.sub, "submitted", "PENDING_APPROVAL", expect=("DRAFT",))
        M.PROPOSALS.labels("PENDING_APPROVAL").inc()
        return out

    async def approve(self, pid: str, c: Caller, version: int, content_hash: str) -> dict:
        row = await self._load(pid)
        if row["created_by"] == c.sub:
            raise Forbidden("le créateur d'un brouillon ne peut pas l'approuver (séparation des rôles)")
        if version != row["version"] or content_hash != row["content_hash"]:
            raise Conflict("APPROVAL_STALE", "version ou empreinte différente du contenu courant : relisez le brouillon avant d'approuver")
        out = await self.repo.transition(pid, c.sub, "approved", "APPROVED", expect=("PENDING_APPROVAL",),
                                         sets="approved_by = %s, approved_at = now(), approved_version = %s, approved_hash = %s", params=(c.sub, version, content_hash),
                                         detail={"version": version, "hash": content_hash}, where_extra="AND version = %s AND content_hash = %s", where_params=(version, content_hash))
        M.PROPOSALS.labels("APPROVED").inc()
        return out

    async def reject(self, pid: str, c: Caller, note: str | None) -> dict:
        out = await self.repo.transition(pid, c.sub, "rejected", "REJECTED", expect=("DRAFT", "PENDING_APPROVAL", "APPROVED"), sets="decision_note = %s", params=(note,))
        M.PROPOSALS.labels("REJECTED").inc()
        return out

    async def edit(self, pid: str, c: Caller, remove_product_ids: list[int]) -> dict:
        row = await self._load(pid)
        if not self._can_touch(row, c):
            raise Forbidden("seul le créateur ou un administrateur peut modifier ce brouillon")
        content = P.remove_lines(row["content"], set(remove_product_ids))
        if content == row["content"]:
            raise Conflict("NOTHING_TO_CHANGE", "aucune des lignes indiquées n'existe dans ce brouillon")
        return await self.repo.edit_proposal(pid, c.sub, content)

    async def execute(self, pid: str, c: Caller, idem: str) -> tuple[dict, bool]:
        """Renvoie (résultat, créé) ; `créé` est faux pour un rejeu de la même clé d'idempotence."""
        out, created = await self.repo.execute_proposal(pid, c.sub, idem)
        if created:
            M.PROPOSALS.labels("COMPLETED").inc()
        return {**out, "note": "exécution SIMULÉE : aucun fournisseur réel n'a été contacté, aucun paiement n'a eu lieu"}, created

"""Orchestration des réceptions de stock : extraction → validation → (exécution automatique selon la politique OU exécution validée par une personne).

Les règles de lecture, de validation et d'écriture sont dans `receipts.py` ; ici on enchaîne les étapes, on persiste après CHACUNE (un arrêt entre deux étapes ne perd rien et ne double rien),
et on applique la politique configurée par un administrateur. Les écritures partent avec le jeton de l'appelant : le service Stock revérifie droits, transactions et règles qualité.
"""
from __future__ import annotations

from typing import Any

from ..core import metrics as M
from ..exceptions import Conflict, NotFound
from . import receipts as R

WRITER_ROLES = frozenset({"admin", "logistics"})          # mêmes rôles que l'écriture de stock (réception, exemplaires) côté service Stock
READER_ROLES = frozenset({"admin", "logistics", "analyst"})
TERMINAL = ("applied", "applying")


class ReceiptService:
    def __init__(self, repo: Any, gateway: Any):
        self.repo, self.gw = repo, gateway

    # ------------------------------------------------------------------------------------------------------------ lecture
    async def view(self, batch_id: str) -> dict[str, Any]:
        batch = await self.repo.get_receipt(batch_id)
        if batch is None:
            raise NotFound()
        lines = await self.repo.receipt_lines(batch_id)
        bal = R.balance(lines)
        return {"id": batch["id"], "receipt_ref": batch["receipt_ref"], "format": batch["source_format"], "name": batch.get("source_name"), "owner": batch["owner_sub"], "mode": batch["mode"],
                "state": "cancelled" if batch["state"] == "cancelled" else bal["state"], "policy_snapshot": batch.get("policy_snapshot"), "created_at": batch.get("created_at"), "balance": bal,
                "lines": [{"id": l["id"], "line_no": l["line_no"], "line_ref": l["line_ref"], "status": l["status"], "reason": l.get("reason"), "raw": l["raw"], "normalized": l.get("normalized"),
                           "attempts": l.get("attempts", 0), "applied_by": l.get("applied_by"), "applied_at": l.get("applied_at"), "effect": l.get("effect")} for l in lines]}

    # ------------------------------------------------------------------------------------------------------- étapes 1 et 2
    async def ingest(self, caller: Any, fmt: str, data: bytes, receipt_ref: str | None, name: str | None, review_only: bool = False, correlation_id: str = "assistant") -> dict[str, Any]:
        """Extrait le document, le persiste, le valide, puis l'applique SEULEMENT si la politique l'autorise. Un rejeu du même document renvoie le même lot, sans rien réécrire."""
        policy = await self.repo.get_receipt_policy()
        parsed = R.parse_receipt(fmt, data, receipt_ref, max_lines=5000)
        batch, created = await self.repo.create_receipt_batch(caller.sub, parsed.receipt_ref, fmt, name, parsed.sha256, correlation_id)
        await self.repo.add_receipt_lines(batch["id"], [{"line_no": l["line_no"], "line_ref": l["line_ref"], "raw": l["raw"], "idempotency_key": R.idempotency_key(parsed.receipt_ref, l["line_ref"])} for l in parsed.lines])
        validation: dict[str, Any] = {"state": "done"}
        try:
            await self._validate(batch, caller, {l["line_ref"]: l for l in parsed.lines})
        except R.ReceiptError as e:
            validation = {"state": "unavailable", "code": e.code, "reason": e.message}
        if not created:
            M.DUPLICATES_PREVENTED.labels("receipt_document_replayed").inc()
        out = {"replayed": not created, "validation": validation, "ignored_columns": parsed.ignored_columns}
        if validation["state"] == "done" and created and not review_only:
            out["auto"] = await self._maybe_auto_apply(batch, caller, policy, fmt, correlation_id)
        await self._refresh_state(batch["id"])
        return {**await self.view(batch["id"]), **out}

    async def _validate(self, batch: dict, caller: Any, parsed_by_ref: dict[str, dict]) -> None:
        """Valide les lignes encore « extraites » (ou, après correction, celles qu'on redemande). Une ligne écrite dans le stock n'est jamais retouchée."""
        lines = [l for l in await self.repo.receipt_lines(batch["id"]) if l["status"] == "extracted"]
        todo = []
        for l in lines:
            p = parsed_by_ref.get(l["line_ref"])
            todo.append(p if p else self._reparse(l))
        if not todo:
            return
        for res in await R.validate_lines(self.gw, caller.token, todo):
            ln = next(x for x in lines if x["line_ref"] == res["line_ref"])
            await self.repo.set_line_validation(ln["id"], res["status"], res["reason"], res["normalized"])

    @staticmethod
    def _reparse(line: dict) -> dict:
        """Reconstruit les champs d'une ligne depuis `raw` stocké (revalidation d'un lot déjà enregistré)."""
        fields: dict[str, Any] = {}
        for k, v in line["raw"].items():
            c = R.CANON.get(R._header(k))
            if c:
                val = R._cell(v) if v is not None else None
                fields[c] = "\x00TOO_LONG" if val is not None and len(val) > R.MAX_CELL else val
        corr = line["raw"].get("_corrections") or {}
        fields.update({k: str(v) for k, v in corr.items()})
        out = {"line_no": line["line_no"], "line_ref": line["line_ref"], "fields": fields, "raw": line["raw"]}
        if "#dup" in line["line_ref"]:
            out["dup_of"] = line["line_ref"].split("#dup")[0]                  # un identifiant de ligne répété reste un doublon, même revalidé
        return out

    async def revalidate(self, batch_id: str, caller: Any) -> dict[str, Any]:
        """Redemande la validation des lignes en attente (données de référence modifiées depuis, par exemple un produit créé) ; les lignes appliquées ne bougent pas."""
        batch = await self.repo.get_receipt(batch_id)
        if batch is None:
            raise NotFound()
        for l in await self.repo.receipt_lines(batch_id):
            if l["status"] in ("pending", "extracted"):
                await self.repo.set_line_validation(l["id"], "extracted", None, None)
        try:
            await self._validate(batch, caller, {})
        except R.ReceiptError as e:
            await self._refresh_state(batch_id)
            return {**await self.view(batch_id), "validation": {"state": "unavailable", "code": e.code, "reason": e.message}}
        await self._refresh_state(batch_id)
        return {**await self.view(batch_id), "validation": {"state": "done"}}

    # --------------------------------------------------------------------------------------------------------- étape 3
    async def _maybe_auto_apply(self, batch: dict, caller: Any, policy: dict, fmt: str, correlation_id: str) -> dict[str, Any]:
        lines = await self.repo.receipt_lines(batch["id"])
        valid = [l for l in lines if l["status"] == "valid"]
        ok, why = R.evaluate_policy(policy, caller.roles & WRITER_ROLES, fmt, len(lines), [l["normalized"] for l in valid])
        snapshot = {"policy": {k: policy.get(k) for k in ("auto_apply_enabled", "allowed_roles", "allowed_warehouses", "allowed_formats", "max_lines", "max_quantity_per_line", "max_total_quantity")},
                    "decision": "auto" if ok else "review", "reasons": why}
        if not ok:
            await self.repo.set_batch_state(batch["id"], R.derive_batch_state(R.balance(lines)["by_status"]), "review", snapshot)
            return {"applied_automatically": False, "reasons": why}
        eligible = []
        for l in valid:
            limit = R.line_limits(policy, l["normalized"])
            if limit:
                await self.repo.set_line_validation(l["id"], "pending", limit, l["normalized"])      # hors politique : une personne décide
            else:
                eligible.append(l)
        await self.repo.set_batch_state(batch["id"], "applying", "auto", snapshot)
        res = await R.apply_lines(self.gw, self.repo, caller.token, caller.sub, batch, eligible, correlation_id)
        return {"applied_automatically": True, **res}

    async def apply(self, batch_id: str, caller: Any, line_refs: list[str] | None = None, correlation_id: str = "assistant") -> dict[str, Any]:
        """Exécution VALIDÉE par une personne : applique les lignes valides (ou rejoue les lignes échouées nommées). Idempotent : une ligne déjà appliquée n'est pas réécrite."""
        batch = await self.repo.get_receipt(batch_id)
        if batch is None:
            raise NotFound()
        if batch["state"] == "cancelled":
            raise Conflict("RECEIPT_CANCELLED", "ce lot est annulé")
        lines = await self.repo.receipt_lines(batch_id)
        want = set(line_refs) if line_refs else None
        if want is not None and not want <= {l["line_ref"] for l in lines}:
            raise Conflict("UNKNOWN_LINE", "une ligne demandée n'appartient pas à ce lot")
        pick = [l for l in lines if (want is None and l["status"] == "valid") or (want is not None and l["line_ref"] in want and l["status"] in ("valid", "failed", "applying"))]
        res = await R.apply_lines(self.gw, self.repo, caller.token, caller.sub, batch, pick, correlation_id)
        await self._refresh_state(batch_id)
        return {**await self.view(batch_id), "execution": res}

    # ---------------------------------------------------------------------------------------------- gestion des lignes
    async def reject_line(self, batch_id: str, line_ref: str, caller: Any, reason: str) -> dict[str, Any]:
        line = next((l for l in await self.repo.receipt_lines(batch_id) if l["line_ref"] == line_ref), None)
        if line is None:
            raise NotFound()
        if not await self.repo.set_line_validation(line["id"], "rejected", f"rejetée par {caller.username} : {reason[:200]}", line.get("normalized")):
            raise Conflict("LINE_ALREADY_WRITTEN", "cette ligne est déjà (ou en train d'être) écrite dans le stock : elle ne peut plus être rejetée")
        await self._refresh_state(batch_id)
        return await self.view(batch_id)

    async def correct_line(self, batch_id: str, line_ref: str, caller: Any, product_id: int | None, warehouse_id: int | None) -> dict[str, Any]:
        """Lève une AMBIGUÏTÉ d'identification (produit, entrepôt). La quantité, l'unité et le numéro de série ne se corrigent pas ici : une ligne erronée se rejette."""
        batch = await self.repo.get_receipt(batch_id)
        line = next((l for l in await self.repo.receipt_lines(batch_id) if l["line_ref"] == line_ref), None)
        if batch is None or line is None:
            raise NotFound()
        if line["status"] not in ("pending", "rejected", "duplicate", "valid"):
            raise Conflict("LINE_NOT_CORRECTABLE", f"ligne {line['status']} : non corrigeable")
        corr = {**(line["raw"].get("_corrections") or {}), **({"product_id": product_id} if product_id else {}), **({"warehouse": warehouse_id} if warehouse_id else {})}
        if not corr:
            raise Conflict("NOTHING_TO_CORRECT", "préciser product_id et/ou warehouse_id")
        line["raw"] = {**line["raw"], "_corrections": {**corr, "by": caller.username}}
        await self.repo.set_line_raw(line["id"], line["raw"])
        await self.repo.set_line_validation(line["id"], "extracted", None, None)
        try:
            await self._validate(batch, caller, {})
        except R.ReceiptError as e:
            await self._refresh_state(batch_id)
            return {**await self.view(batch_id), "validation": {"state": "unavailable", "code": e.code, "reason": e.message}}
        await self._refresh_state(batch_id)
        return await self.view(batch_id)

    async def cancel(self, batch_id: str, caller: Any) -> dict[str, Any]:
        lines = await self.repo.receipt_lines(batch_id)
        if any(l["status"] in TERMINAL for l in lines):
            raise Conflict("RECEIPT_ALREADY_WRITTEN", "des lignes sont déjà écrites dans le stock : annuler le lot n'annule pas ces mouvements (utiliser un ajustement d'inventaire tracé)")
        await self.repo.set_batch_state(batch_id, "cancelled")
        for l in lines:
            await self.repo.set_line_validation(l["id"], "rejected", f"lot annulé par {caller.username}", l.get("normalized"))
        return {**await self.view(batch_id), "state": "cancelled"}

    async def _refresh_state(self, batch_id: str) -> None:
        batch = await self.repo.get_receipt(batch_id)
        if batch and batch["state"] != "cancelled":
            await self.repo.set_batch_state(batch_id, R.balance(await self.repo.receipt_lines(batch_id))["state"])

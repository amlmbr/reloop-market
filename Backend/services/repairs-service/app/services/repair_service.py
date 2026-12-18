"""Cas d'usage de repairs-service. Règles :
  * l'ACCEPTATION d'une proposition est une décision UTILISATEUR explicite : la correspondance seule ne réserve jamais rien ;
  * la réservation de l'exemplaire est faite par stock-service (idempotente) AVANT de marquer la demande « ACCEPTED » ; si l'appel
    échoue, la demande reste « MATCHED » (aucune réservation fantôme) ; si l'état est INCONNU (timeout), la nouvelle tentative rejoue la même clé ;
  * chaque changement d'état écrit l'historique (append-only) et l'événement d'outbox dans la MÊME transaction ;
  * l'identité de l'auteur vient du jeton validé, jamais du corps de la requête.
Le SQL est dans RepairRepository ; les appels aux autres services sont dans Neighbours (clients) ; la recommandation et l'aide à la
décision sont dans recommendation_service.
"""
from __future__ import annotations

import hashlib
import json
import logging
import uuid
from datetime import date, datetime
from typing import Any

from ..clients.neighbours import Neighbours
from ..core.config import Settings
from ..exceptions import Conflict, NotFound, Refused, Upstream
from ..repositories.repair_repository import RepairRepository
from ..security.viewer import CAN_COMPLETE, Viewer
from .matching import match_needs
from .visibility import load_visible

log = logging.getLogger("reloop.repairs")
OPEN_STATES = ("SUBMITTED", "MATCHED", "NO_MATCH", "ACCEPTED")


def iso(v: Any) -> Any:
    return v.isoformat() if isinstance(v, (datetime, date)) else v


def needs_of(row: dict) -> list[str | None]:
    """Les BESOINS d'un dossier : la catégorie principale puis les catégories complémentaires (tous obligatoires). Sans catégorie : un besoin unique non précisé."""
    cat = row.get("category")
    return [cat, *list(row.get("additional_categories") or [])] if cat else [None]


def unit_ids_of(p: dict) -> list[str]:
    return [str(u) for u in (p.get("unit_ids") or [p["unit_id"]])]


def body_hash(body: dict) -> str:
    return hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":"), default=str).encode()).hexdigest()


def repair_links(rid: str, status: str) -> dict:
    """Liens HATEOAS : ce que l'état du dossier permet ; les droits restent vérifiés à l'appel."""
    base = f"/v1/repairs/{rid}"
    links = {"self": {"href": base, "method": "GET"}, "collection": {"href": "/v1/repairs", "method": "GET"}}
    if status in ("SUBMITTED", "MATCHED", "NO_MATCH"):
        links["match"] = {"href": f"{base}/match", "method": "POST"}
    if status in ("SUBMITTED", "MATCHED", "NO_MATCH", "ACCEPTED"):
        links["cancel"] = {"href": f"{base}/cancel", "method": "POST"}
    if status == "ACCEPTED":
        links["complete"] = {"href": f"{base}/complete", "method": "POST"}
    return links


def same_round(current: dict, stored: list[dict], status: str, report: dict, proposals: list) -> bool:
    """Vrai si une nouvelle recherche redonne exactement le tour en cours, encore entièrement ouvert (rien de refusé ni d'indisponible)."""
    live = sorted((row for row in stored if row["status"] != "SUPERSEDED"), key=lambda row: row["rank"])
    if current["status"] != status or current["match_report"] != report or any(row["status"] != "PROPOSED" for row in live):
        return False
    return ([(unit_ids_of(r), r["price_cents"], r["grade"], r["match_type"], r.get("need_category")) for r in live]
            == [(list(getattr(p, "unit_ids", None) or [str(p.unit_id)]), p.price_cents, p.grade, p.match_type, getattr(p, "need_category", None)) for p in proposals])


class RepairService:
    def __init__(self, repo: RepairRepository, neighbours: Neighbours, settings: Settings):
        self.repo, self.n, self.s = repo, neighbours, settings

    # ---- visibilité ---------------------------------------------------------------------------------------------
    def _load(self, c, rid: uuid.UUID, v: Viewer, lock: bool = False) -> dict:
        return load_visible(self.repo, c, rid, v, lock)

    # ---- sérialisation ------------------------------------------------------------------------------------------
    def _proposal(self, p: dict, v: Viewer) -> dict:
        out = {"id": str(p["id"]), "rank": p["rank"], "product_id": p["product_id"], "product_sku": p["product_sku"], "product_name": p["product_name"],
               "unit_serial": p["unit_serial"], "grade": p["grade"], "price_cents": p["price_cents"], "match_type": p["match_type"], "score": p["score"],
               "explanation": p["explanation"], "status": p["status"], "decided_at": iso(p["decided_at"]), "need_category": p.get("need_category"), "quantity": len(unit_ids_of(p))}
        if v.is_staff:  # aucune donnée d'entrepôt ni identifiant interne pour un client
            out.update({"unit_id": str(p["unit_id"]), "warehouse_id": p["warehouse_id"], "reservation_id": str(p["reservation_id"]) if p["reservation_id"] else None})
        return out

    def _view(self, c, row: dict, v: Viewer, full: bool = True) -> dict:
        out = {"id": str(row["id"]), "status": row["status"], "equipment_model": row["equipment_model"], "equipment_serial": row["equipment_serial"],
               "category": row["category"], "sector": row.get("sector"), "additional_categories": list(row.get("additional_categories") or []), "symptom": row["symptom"], "budget_cents": row["budget_cents"],
               "quantity": row["quantity"], "urgency": row["urgency"], "due_date": iso(row["due_date"]), "documents": row["documents"] or [],
               "overdue": bool(row["due_date"] and row["due_date"] < date.today() and row["status"] in ("SUBMITTED", "MATCHED", "NO_MATCH", "ACCEPTED")), "requester": row["requester_label"],
               "match_error": row["match_error"], "matched_at": iso(row["matched_at"]), "created_at": iso(row["created_at"]), "updated_at": iso(row["updated_at"]),
               "completed_at": iso(row["completed_at"]), "cancelled_at": iso(row["cancelled_at"])}
        out["_links"] = repair_links(str(row["id"]), row["status"])
        if full:
            props = self.repo.proposals_of(c, row["id"])
            current = [p for p in props if p["status"] in ("PROPOSED", "ACCEPTED", "REJECTED", "UNAVAILABLE")]
            out["proposals"] = [self._proposal(p, v) for p in current]
            out["excluded"] = (row["match_report"] or {}).get("excluded", [])
            out["considered_products"] = (row["match_report"] or {}).get("considered_products")
            accepted = [p for p in props if p["status"] == "ACCEPTED"]
            out["accepted_proposal_id"] = str(accepted[0]["id"]) if accepted else None
            out["accepted_proposal_ids"] = [str(p["id"]) for p in accepted]
            # Couverture PAR BESOIN : proposition -> réservation (proposition acceptée) -> consommation (installation à la clôture). Un dossier n'est « couvert » que si TOUS ses besoins le sont.
            needs = []
            for need in needs_of(row):
                acc = next((p for p in accepted if (p.get("need_category") or None) == need), None)
                opened = [p for p in current if p["status"] == "PROPOSED" and (p.get("need_category") or None) == need]
                stage = "INSTALLED" if acc and row["status"] == "COMPLETED" else "RESERVED" if acc else "PROPOSED" if opened else "NONE"
                needs.append({"category": need, "covered": acc is not None, "stage": stage, "accepted_proposal_id": str(acc["id"]) if acc else None, "open_proposals": len(opened)})
            out["needs"] = needs
            done = sum(1 for n in needs if n["covered"])
            out["coverage"] = {"required": len(needs), "covered": done, "complete": done == len(needs), "missing": [n["category"] for n in needs if not n["covered"]]}
            hist = self.repo.events_of(c, row["id"])
            from .repairer_service import assignment_of          # import tardif : repairer_service importe `iso` de ce module
            out["assignment"] = assignment_of(self.repo, c, row["id"], v)
            out["history"] = [{"event_type": h["event_type"], "from_status": h["from_status"], "to_status": h["to_status"],
                               "actor": h["actor"] if v.is_staff else ("vous" if h["actor"] == v.username else "équipe ReLoop"), "detail": h["detail"] if v.is_staff else {},
                               "occurred_at": iso(h["occurred_at"])} for h in hist]
        return out

    # ---- création ------------------------------------------------------------------------------------------------
    def create(self, v: Viewer, body: dict, idem_key: str, cid: str) -> tuple[int, dict]:
        scope, h = "POST /v1/repairs", body_hash(body)
        rid = uuid.uuid4()
        with self.repo.connection() as c:
            with c.transaction():
                prior = self.repo.find_idempotency(c, scope, v.sub, idem_key)
                if not prior and not self.repo.insert_idempotency(c, scope, v.sub, idem_key, h, rid):
                    prior = self.repo.find_idempotency(c, scope, v.sub, idem_key)
                if prior:
                    if prior["request_hash"] != h:
                        raise Conflict("IDEMPOTENCY_KEY_REUSED", "cette clé d'idempotence a déjà servi pour une demande différente")
                    rid, replay = uuid.UUID(prior["response_body"]["id"]), True
                else:
                    replay = False
                    self.repo.insert_request(c, rid, v.sub, v.username, body)
                    self.repo.history(c, rid, "REQUESTED", None, "SUBMITTED", v.username)
                    self.repo.outbox(c, "repair.requested", rid, {"equipment_model": body["equipment_model"].strip(), "category": body.get("category"), "status": "SUBMITTED"}, cid)
        if not replay:
            self.run_matching(rid, v, cid, system=True)
        return 201, self.detail(rid, v)

    # ---- correspondance ----------------------------------------------------------------------------------------
    def run_matching(self, rid: uuid.UUID, v: Viewer, cid: str, system: bool = False) -> None:
        """Recalcule les propositions de CHAQUE besoin encore non couvert (pièce principale et complémentaires). Si catalogue/inventaire sont injoignables, la demande reste en l'état
        avec un message : on peut relancer. Un besoin déjà couvert (proposition acceptée, exemplaires réservés) n'est jamais recalculé ni défait."""
        with self.repo.connection() as c:
            row = self._load(c, rid, v)
            covered = {a["need_category"] or None for a in self.repo.accepted_proposals(c, rid)}
        if row["status"] not in ("SUBMITTED", "MATCHED", "NO_MATCH"):
            raise Conflict("INVALID_STATE", f"la correspondance ne peut pas être relancée : demande « {row['status']} »")
        needs = [n for n in needs_of(row) if n not in covered]
        try:
            products = self.n.products()
            wanted = {p["productId"] for p in products if p["status"] == "ACTIVE" and p["lifecycle"] == "PUBLISHED"
                      and any(" ".join(x["equipmentModel"].split()).casefold() == " ".join(row["equipment_model"].split()).casefold() for x in p["compatibility"])}
            units = self.n.certified_units(wanted)
        except Upstream as e:
            with self.repo.connection() as c:
                self.repo.set_match_error(c, rid, f"Recherche impossible pour le moment ({e}). Réessayez dans un instant.")
            return
        proposals, excluded, considered = match_needs(row["equipment_model"], needs, row["budget_cents"], products, units, row["quantity"])
        actor = "système" if system else v.username
        with self.repo.connection() as c, c.transaction():
            cur = self._load(c, rid, v, lock=True)
            if cur["status"] not in ("SUBMITTED", "MATCHED", "NO_MATCH"):
                raise Conflict("INVALID_STATE", f"la demande a changé entre-temps (« {cur['status']} »)")
            status = "MATCHED" if (proposals or covered) else "NO_MATCH"
            report = {"considered_products": considered, "wanted_model": row["equipment_model"],
                      "excluded": [{"product_id": e.product_id, "product_sku": e.product_sku, "product_name": e.product_name, "reasons": e.reasons,
                                    **({"need_category": e.need_category} if e.need_category else {})} for e in excluded]}
            if same_round(cur, [p for p in self.repo.proposals_of(c, rid) if p["status"] != "ACCEPTED"], status, report, proposals):
                if cur["match_error"]:
                    self.repo.set_match_error(c, rid, None)
                return          # rien n'a changé : ni nouveau tour, ni ligne d'historique, ni événement
            # une nouvelle recherche ouvre un nouveau tour : l'ancien (ouvert, refusé ou devenu indisponible) est remplacé ; l'historique garde la trace
            self.repo.supersede_for_new_round(c, rid)
            for i, p in enumerate(proposals, 1):
                self.repo.insert_proposal(c, rid, i, p)
            self.repo.set_matched(c, rid, status, report)
            self.repo.history(c, rid, "MATCHED", cur["status"], status, actor, {"proposals": len(proposals), "excluded": len(excluded), "considered_products": considered, "needs": needs})
            self.repo.outbox(c, "repair.matched", rid, {"status": status, "proposals": len(proposals), "excluded": len(excluded)}, cid)

    SYSTEM = Viewer("system", "système", frozenset({"admin"}))   # acteur technique de la surveillance : jamais exposé par l'API

    def rematch_waiting(self) -> int:
        """Relance la correspondance des demandes qui attendent (SUBMITTED, NO_MATCH) ; renvoie le nombre de demandes qui ont maintenant des propositions.
        Silencieux quand rien ne change (aucune écriture, aucun événement) ; ne réserve jamais (réservation = décision de l'utilisateur)."""
        with self.repo.connection() as c:
            rows = self.repo.waiting_requests(c)
        if not rows:
            return 0
        products = self.n.products()
        models = {" ".join(r["equipment_model"].split()).casefold() for r in rows}
        wanted = {p["productId"] for p in products if p["status"] == "ACTIVE" and p["lifecycle"] == "PUBLISHED"
                  and any(" ".join(x["equipmentModel"].split()).casefold() in models for x in p["compatibility"])}
        units = self.n.certified_units(wanted)
        changed = 0
        for r in rows:
            proposals, _, _ = match_needs(r["equipment_model"], needs_of(r), r["budget_cents"], products, units, r["quantity"])
            if not proposals:
                continue
            try:
                self.run_matching(r["id"], self.SYSTEM, "auto-match", system=True)
                changed += 1
            except (Conflict, Upstream):
                continue          # la demande a changé entre-temps, ou un voisin est indisponible : le tour suivant réessaiera
        return changed

    # ---- lecture -------------------------------------------------------------------------------------------------
    def detail(self, rid: uuid.UUID, v: Viewer) -> dict:
        with self.repo.connection() as c:
            row = self._load(c, rid, v)
        if row["status"] in ("ACCEPTED", "MATCHED"):
            self._reconcile(rid, v)
        with self.repo.connection() as c:
            return self._view(c, self._load(c, rid, v), v)

    def list(self, v: Viewer, status: str | None, page: int, page_size: int, urgency: str | None = None, overdue: bool = False, sort: str | None = None) -> dict:
        where, params = ["1=1"], []
        if not v.is_staff:
            where.append("created_by = %s"); params.append(v.sub)
        if status:
            where.append("status = %s"); params.append(status)
        if urgency:
            where.append("urgency = %s"); params.append(urgency)
        if overdue:
            where.append("due_date < current_date AND status IN ('SUBMITTED','MATCHED','NO_MATCH','ACCEPTED')")
        with self.repo.connection() as c:
            total = self.repo.count_requests(c, ' AND '.join(where), params)
            rows = self.repo.page_requests(c, ' AND '.join(where), params, page_size, (page - 1) * page_size, priority=sort == "priority")
            return {"items": [self._view(c, r, v, full=False) for r in rows], "total": total, "page": page, "page_size": page_size}

    def _reconcile(self, rid: uuid.UUID, v: Viewer) -> None:
        """Une proposition acceptée dont un exemplaire a été rendu au stock (expiration, libération manuelle) redevient indisponible ; une demande ACCEPTED repasse alors MATCHED :
        jamais d'acceptation fantôme, et jamais de couverture déclarée sur un exemplaire qui n'est plus réservé."""
        with self.repo.connection() as c:
            accepted = self.repo.accepted_proposals(c, rid)
        lost = []
        for p in accepted:
            for uid in unit_ids_of(p):
                try:
                    unit = self.n.unit(uid)
                except Upstream:
                    return  # inventaire injoignable : on ne modifie rien sur une information absente
                if not (unit and unit["status"] in ("RESERVED", "INSTALLED")):
                    lost.append((p, unit["status"] if unit else "inconnu"))
                    break
        if not lost:
            return
        with self.repo.connection() as c, c.transaction():
            cur = self.repo.request_status_for_update(c, rid)
            if cur["status"] not in ("ACCEPTED", "MATCHED"):
                return
            for p, unit_status in lost:
                self.repo.mark_unavailable(c, p["id"])
                self.repo.history(c, rid, "RESERVATION_LOST", cur["status"], "MATCHED", "système", {"unit_status": unit_status, "need_category": p["need_category"]})
            if cur["status"] == "ACCEPTED":
                self.repo.set_status(c, rid, "MATCHED")
            self.repo.outbox(c, "repair.matched", rid, {"status": "MATCHED", "reason": "RESERVATION_LOST"})

    # ---- décisions utilisateur -----------------------------------------------------------------------------------
    def _decider(self, v: Viewer) -> None:
        if v.is_staff and not v.can_decide:
            raise PermissionError()  # logistics / analyst : lecture seule sur les décisions client

    def _already_accepted(self, c, rid: uuid.UUID, pid: uuid.UUID) -> bool:
        """La même décision est déjà enregistrée (double clic, renvoi) : on la rejoue, et surtout on ne rend pas ses exemplaires."""
        return any(a["id"] == pid for a in self.repo.accepted_proposals(c, rid))

    def accept(self, rid: uuid.UUID, pid: uuid.UUID, v: Viewer, idem_key: str, cid: str) -> dict:
        """Accepte UNE proposition = couvre UN besoin (réserve tous ses exemplaires : quantité). La demande passe ACCEPTED quand TOUS les besoins sont couverts ; avant, elle reste MATCHED."""
        self._decider(v)
        with self.repo.connection() as c:
            row = self._load(c, rid, v)
            prop = self.repo.find_proposal(c, pid, rid)
        if prop is None:
            raise NotFound()
        if row["status"] != "MATCHED" or prop["status"] != "PROPOSED":
            with self.repo.connection() as c:
                if self._already_accepted(c, rid, pid):
                    return self.detail(rid, v)  # rejeu idempotent
        if row["status"] != "MATCHED":
            raise Conflict("INVALID_STATE", f"acceptation impossible : demande « {row['status']} »")
        if prop["status"] != "PROPOSED":
            raise Conflict("PROPOSAL_NOT_OPEN", f"cette proposition n'est plus ouverte (« {prop['status']} »)")
        units = unit_ids_of(prop)
        reservations: list[str] = []
        done: list[str] = []
        try:  # 1. réservation de CHAQUE exemplaire (idempotente : même clé + même exemplaire + même réparation = même résultat)
            for i, uid in enumerate(units):
                unit = self.n.reserve_unit(uid, str(rid), f"accept-{pid}" if i == 0 else f"accept-{pid}-{i}")
                reservations.append(unit["reservation_id"])
                done.append(uid)
        except Refused as e:
            if e.status == 409:
                with self.repo.connection() as c:
                    if self._already_accepted(c, rid, pid):
                        return self.detail(rid, v)
                for uid in done:                      # une réservation partielle est défaite : on ne garde jamais « 2 exemplaires sur 3 »
                    try:
                        self.n.release_unit(uid, "PARTIAL_ACCEPTANCE")
                    except (Upstream, Refused):
                        log.error("exemplaire à libérer manuellement", extra={"unit_id": uid, "repair_id": str(rid)})
                with self.repo.connection() as c, c.transaction():
                    self.repo.mark_unavailable_if_proposed(c, pid)
                    self.repo.history(c, rid, "PROPOSAL_UNAVAILABLE", row["status"], row["status"], v.username, {"proposal_id": str(pid), "code": e.code, "need_category": prop["need_category"]})
                raise Conflict("PROPOSAL_UNAVAILABLE", "cet exemplaire vient d'être attribué à quelqu'un d'autre ou n'est plus disponible : relancez la recherche pour obtenir de nouvelles propositions") from e
            raise
        # 2. décision enregistrée (si une autre décision a gagné entre-temps, on rend les exemplaires)
        try:
            with self.repo.connection() as c, c.transaction():
                cur = self._load(c, rid, v, lock=True)
                if not self._already_accepted(c, rid, pid):
                    if cur["status"] != "MATCHED":
                        raise Conflict("INVALID_STATE", f"la demande a changé entre-temps (« {cur['status']} »)")
                    self.repo.accept_proposal(c, pid, reservations[0])
                    self.repo.supersede_other_proposals(c, rid, pid, prop["need_category"])
                    covered = {a["need_category"] or None for a in self.repo.accepted_proposals(c, rid)}
                    complete = all(n in covered for n in needs_of(cur))
                    if complete:
                        self.repo.set_status(c, rid, "ACCEPTED")
                    self.repo.history(c, rid, "ACCEPTED" if complete else "NEED_COVERED", "MATCHED", "ACCEPTED" if complete else "MATCHED", v.username,
                                      {"proposal_id": str(pid), "unit_serial": prop["unit_serial"], "need_category": prop["need_category"], "units": len(units), "complete": complete,
                                       "on_behalf": row["created_by"] != v.sub})
                    self.repo.outbox(c, "repair.accepted", rid, {"proposal_id": str(pid), "product_id": prop["product_id"], "unit_id": str(prop["unit_id"]), "grade": prop["grade"],
                                                                 "need_category": prop["need_category"], "complete": complete}, cid)
        except Conflict:
            for uid in units:
                try:
                    self.n.release_unit(uid, "ACCEPTANCE_LOST_RACE")
                except (Upstream, Refused):
                    log.error("exemplaire à libérer manuellement", extra={"unit_id": uid, "repair_id": str(rid)})
            raise
        return self.detail(rid, v)

    def reject(self, rid: uuid.UUID, pid: uuid.UUID, v: Viewer) -> dict:
        self._decider(v)
        with self.repo.connection() as c, c.transaction():
            row = self._load(c, rid, v, lock=True)
            prop = self.repo.proposal_status(c, pid, rid)
            if prop is None:
                raise NotFound()
            if row["status"] != "MATCHED" or prop["status"] != "PROPOSED":
                raise Conflict("INVALID_STATE", "seule une proposition ouverte d'une demande « MATCHED » peut être refusée")
            self.repo.reject_proposal(c, pid)
            self.repo.history(c, rid, "PROPOSAL_REJECTED", row["status"], row["status"], v.username, {"proposal_id": str(pid)})
        return self.detail(rid, v)

    def cancel(self, rid: uuid.UUID, v: Viewer, reason: str | None, cid: str) -> dict:
        self._decider(v)
        with self.repo.connection() as c:
            row = self._load(c, rid, v)
            accepted = self.repo.accepted_proposals(c, rid)
        if row["status"] == "CANCELLED":
            return self.detail(rid, v)
        if row["status"] not in OPEN_STATES:
            raise Conflict("INVALID_STATE", f"annulation impossible : demande « {row['status']} »")
        for acc in accepted:  # on rend les exemplaires D'ABORD : si l'inventaire est injoignable, la demande n'est pas annulée (nouvelle tentative possible)
            for uid in unit_ids_of(acc):
                try:
                    self.n.release_unit(uid, "REPAIR_CANCELLED")
                except Refused as e:
                    if e.status != 409:
                        raise
        with self.repo.connection() as c, c.transaction():
            cur = self._load(c, rid, v, lock=True)
            if cur["status"] == "CANCELLED":    # double envoi simultané : l'autre requête a déjà tout écrit
                return self._view(c, cur, v)
            if cur["status"] not in OPEN_STATES:
                raise Conflict("INVALID_STATE", f"la demande a changé entre-temps (« {cur['status']} »)")
            self.repo.supersede_proposed(c, rid)
            self.repo.set_cancelled(c, rid)
            self.repo.history(c, rid, "CANCELLED", cur["status"], "CANCELLED", v.username, {"reason": (reason or "")[:300]})
            self.repo.outbox(c, "repair.cancelled", rid, {"from_status": cur["status"]}, cid)
        return self.detail(rid, v)

    def complete(self, rid: uuid.UUID, v: Viewer, installed_on: str | None, cid: str) -> dict:
        """Clôture = consommation réelle : TOUS les exemplaires réservés (un par besoin, quantité comprise) sont installés sur l'équipement. Exige que tous les besoins soient couverts."""
        if not (v.roles & CAN_COMPLETE):
            raise PermissionError()
        with self.repo.connection() as c:
            row = self._load(c, rid, v)
            accepted = self.repo.accepted_proposals(c, rid)
        if row["status"] == "COMPLETED":
            return self.detail(rid, v)
        if row["status"] != "ACCEPTED" or not accepted:
            raise Conflict("INVALID_STATE", f"clôture impossible : demande « {row['status']} »")
        target = (installed_on or f"{row['equipment_model']}" + (f" n° {row['equipment_serial']}" if row["equipment_serial"] else "")).strip()
        installed = []
        try:
            for acc in accepted:
                for uid in unit_ids_of(acc):
                    self.n.install_unit(uid, str(rid), target)  # la pièce sort du stock : l'exemplaire est INSTALLED sur cet équipement
                    installed.append(uid)
        except Refused as e:
            raise Conflict("INSTALLATION_REFUSED", f"l'inventaire refuse l'installation : {e.message}") from e
        with self.repo.connection() as c, c.transaction():
            cur = self._load(c, rid, v, lock=True)
            if cur["status"] == "COMPLETED":    # double envoi simultané : ni second historique ni second événement
                return self._view(c, cur, v)
            if cur["status"] != "ACCEPTED":
                raise Conflict("INVALID_STATE", f"la demande a changé entre-temps (« {cur['status']} »)")
            self.repo.set_completed(c, rid)
            self.repo.history(c, rid, "COMPLETED", cur["status"], "COMPLETED", v.username, {"installed_on": target, "unit_serial": accepted[0]["unit_serial"], "units_installed": len(installed)})
            self.repo.outbox(c, "repair.completed", rid, {"product_id": accepted[0]["product_id"], "unit_id": str(accepted[0]["unit_id"]), "units": installed}, cid)
        return self.detail(rid, v)

    # ---- modèles d'équipement connus (issus du catalogue : rien d'inventé) -------------------------------------------
    def equipment_models(self) -> list[dict]:
        seen: dict[str, dict] = {}
        for p in self.n.products():
            for c in p["compatibility"]:
                key = " ".join(c["equipmentModel"].split()).casefold()
                e = seen.setdefault(key, {"model": " ".join(c["equipmentModel"].split()), "products": 0, "validated": 0, "sectors": []})
                e["products"] += 1
                if p.get("sector") and p["sector"] not in e["sectors"]:
                    e["sectors"].append(p["sector"])           # secteur(s) des références compatibles : la boutique filtre les équipements par secteur
                e["validated"] += 1 if c["validated"] else 0
        return sorted(seen.values(), key=lambda e: e["model"].casefold())

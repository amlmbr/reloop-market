"""Cas d'usage de repairs-service. Règles :
  * l'ACCEPTATION d'une proposition est une décision UTILISATEUR explicite : la correspondance seule ne réserve jamais rien ;
  * la réservation de l'exemplaire est faite par stock-service (idempotente) AVANT de marquer la demande « ACCEPTED » ; si l'appel
    échoue, la demande reste « MATCHED » (aucune réservation fantôme) ; si l'état est INCONNU (timeout), la nouvelle tentative rejoue la même clé ;
  * chaque changement d'état écrit l'historique (append-only) et l'événement d'outbox dans la MÊME transaction ;
  * l'identité de l'auteur vient du jeton validé, jamais du corps de la requête.
Le SQL est dans RepairRepository ; les appels aux autres services sont dans Neighbours (clients).
"""
from __future__ import annotations

import hashlib
import json
import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from ..clients.neighbours import Neighbours
from ..core.config import Settings
from ..exceptions import Conflict, NotFound, Refused, Upstream
from ..repositories.repair_repository import RepairRepository
from ..security.viewer import CAN_COMPLETE, Viewer
from .matching import match
from .product_recs import MAX_LIMIT, Need, history_need, norm, popularity_signal, recommend as recommend_parts
from .recommendations import Demand, build_forecast, infer_category, plan_purchases, plan_purchases_multipart, week_start

log = logging.getLogger("reloop.repairs")
OPEN_STATES = ("SUBMITTED", "MATCHED", "NO_MATCH", "ACCEPTED")


def iso(v: Any) -> Any:
    return v.isoformat() if isinstance(v, datetime) else v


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
    return ([(str(r["unit_id"]), r["price_cents"], r["grade"], r["match_type"]) for r in live]
            == [(str(p.unit_id), p.price_cents, p.grade, p.match_type) for p in proposals])


class RepairService:
    def __init__(self, repo: RepairRepository, neighbours: Neighbours, settings: Settings):
        self.repo, self.n, self.s = repo, neighbours, settings

    # ---- visibilité ---------------------------------------------------------------------------------------------
    @staticmethod
    def _visible(row: dict | None, v: Viewer) -> bool:
        return row is not None and (v.is_staff or row["created_by"] == v.sub)

    def _load(self, c, rid: uuid.UUID, v: Viewer, lock: bool = False) -> dict:
        row = self.repo.find_request(c, rid, lock)
        if not self._visible(row, v):
            raise NotFound()  # 404 aussi pour « existe mais appartient à un autre » : pas de fuite d'existence
        return row

    # ---- sérialisation ------------------------------------------------------------------------------------------
    def _proposal(self, p: dict, v: Viewer) -> dict:
        out = {"id": str(p["id"]), "rank": p["rank"], "product_id": p["product_id"], "product_sku": p["product_sku"], "product_name": p["product_name"],
               "unit_serial": p["unit_serial"], "grade": p["grade"], "price_cents": p["price_cents"], "match_type": p["match_type"], "score": p["score"],
               "explanation": p["explanation"], "status": p["status"], "decided_at": iso(p["decided_at"])}
        if v.is_staff:  # aucune donnée d'entrepôt ni identifiant interne pour un client
            out.update({"unit_id": str(p["unit_id"]), "warehouse_id": p["warehouse_id"], "reservation_id": str(p["reservation_id"]) if p["reservation_id"] else None})
        return out

    def _view(self, c, row: dict, v: Viewer, full: bool = True) -> dict:
        out = {"id": str(row["id"]), "status": row["status"], "equipment_model": row["equipment_model"], "equipment_serial": row["equipment_serial"],
               "category": row["category"], "additional_categories": list(row.get("additional_categories") or []), "symptom": row["symptom"], "budget_cents": row["budget_cents"], "requester": row["requester_label"],
               "match_error": row["match_error"], "matched_at": iso(row["matched_at"]), "created_at": iso(row["created_at"]), "updated_at": iso(row["updated_at"]),
               "completed_at": iso(row["completed_at"]), "cancelled_at": iso(row["cancelled_at"])}
        out["_links"] = repair_links(str(row["id"]), row["status"])
        if full:
            props = self.repo.proposals_of(c, row["id"])
            current = [p for p in props if p["status"] in ("PROPOSED", "ACCEPTED", "REJECTED", "UNAVAILABLE")]
            out["proposals"] = [self._proposal(p, v) for p in current]
            out["excluded"] = (row["match_report"] or {}).get("excluded", [])
            out["considered_products"] = (row["match_report"] or {}).get("considered_products")
            out["accepted_proposal_id"] = next((str(p["id"]) for p in props if p["status"] == "ACCEPTED"), None)
            hist = self.repo.events_of(c, row["id"])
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
        """Recalcule les propositions. Si catalogue/inventaire sont injoignables, la demande reste en l'état avec un message : on peut relancer."""
        with self.repo.connection() as c:
            row = self._load(c, rid, v)
        if row["status"] not in ("SUBMITTED", "MATCHED", "NO_MATCH"):
            raise Conflict("INVALID_STATE", f"la correspondance ne peut pas être relancée : demande « {row['status']} »")
        try:
            products = self.n.products()
            wanted = {p["productId"] for p in products if p["status"] == "ACTIVE" and p["lifecycle"] == "PUBLISHED"
                      and any(" ".join(x["equipmentModel"].split()).casefold() == " ".join(row["equipment_model"].split()).casefold() for x in p["compatibility"])}
            units = self.n.certified_units(wanted)
        except Upstream as e:
            with self.repo.connection() as c:
                self.repo.set_match_error(c, rid, f"Recherche impossible pour le moment ({e}). Réessayez dans un instant.")
            return
        proposals, excluded, considered = match(row["equipment_model"], row["category"], row["budget_cents"], products, units)
        actor = "système" if system else v.username
        with self.repo.connection() as c, c.transaction():
            cur = self._load(c, rid, v, lock=True)
            if cur["status"] not in ("SUBMITTED", "MATCHED", "NO_MATCH"):
                raise Conflict("INVALID_STATE", f"la demande a changé entre-temps (« {cur['status']} »)")
            status = "MATCHED" if proposals else "NO_MATCH"
            report = {"considered_products": considered, "wanted_model": row["equipment_model"],
                      "excluded": [{"product_id": e.product_id, "product_sku": e.product_sku, "product_name": e.product_name, "reasons": e.reasons} for e in excluded]}
            if same_round(cur, self.repo.proposals_of(c, rid), status, report, proposals):
                if cur["match_error"]:
                    self.repo.set_match_error(c, rid, None)
                return          # rien n'a changé : ni nouveau tour, ni ligne d'historique, ni événement
            # une nouvelle recherche ouvre un nouveau tour : tout l'ancien (ouvert, refusé ou devenu indisponible) est remplacé ; l'historique garde la trace
            self.repo.supersede_for_new_round(c, rid)
            for i, p in enumerate(proposals, 1):
                self.repo.insert_proposal(c, rid, i, p)
            self.repo.set_matched(c, rid, status, report)
            self.repo.history(c, rid, "MATCHED", cur["status"], status, actor, {"proposals": len(proposals), "excluded": len(excluded), "considered_products": considered})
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
            proposals, _, _ = match(r["equipment_model"], r["category"], r["budget_cents"], products, units)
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
        if row["status"] == "ACCEPTED":
            self._reconcile(rid, v)
        with self.repo.connection() as c:
            return self._view(c, self._load(c, rid, v), v)

    def list(self, v: Viewer, status: str | None, page: int, page_size: int) -> dict:
        where, params = ["1=1"], []
        if not v.is_staff:
            where.append("created_by = %s"); params.append(v.sub)
        if status:
            where.append("status = %s"); params.append(status)
        with self.repo.connection() as c:
            total = self.repo.count_requests(c, ' AND '.join(where), params)
            rows = self.repo.page_requests(c, ' AND '.join(where), params, page_size, (page - 1) * page_size)
            return {"items": [self._view(c, r, v, full=False) for r in rows], "total": total, "page": page, "page_size": page_size}

    # ---- recommandations de pièces (A4, V1) : ouvertes aux clients (leurs propres données) et au personnel -------------------------------------
    MAX_UNIT_LOOKUPS = 40       # borne des produits dont le stock est lu par requête : l'éligibilité est testée d'abord sur le catalogue, puis sur le stock des seuls candidats

    def recommendations(self, v: Viewer, context: str, repair_id: uuid.UUID | None, product_id: int | None, equipment_model: str | None,
                        category: str | None, budget_cents: int | None, limit: int) -> dict:
        products = self.n.products()
        reference = None
        basis: dict[str, Any] = {}
        if context == "repair":
            model = (equipment_model or "").strip()
            if repair_id is not None:
                with self.repo.connection() as c:
                    row = self._load(c, repair_id, v)            # 404 si le dossier n'est pas visible : mêmes règles que le détail d'un dossier
                model = row["equipment_model"]
                category = category or row["category"]
                budget_cents = budget_cents if budget_cents is not None else row["budget_cents"]
                basis["repair_id"] = str(repair_id)
            if not model:
                raise Conflict("MODEL_REQUIRED", "indiquez un dossier de réparation ou un modèle d'équipement")
            need = Need(models={norm(model): 1.0}, category=category, budget_cents=budget_cents, explicit=True)
            basis["equipment_model"] = model
        elif context == "workshop":
            with self.repo.connection() as c:
                rows = self.repo.workshop_history(c, v.sub)
            if rows:
                need = history_need([(r["equipment_model"], 1) for r in rows], category=category, budget_cents=budget_cents)
                basis["history_requests"] = len(rows)
            else:
                model = (equipment_model or "").strip()
                need = Need(models={norm(model): 1.0} if model else {}, category=category, budget_cents=budget_cents, explicit=bool(model or category))
                basis["history_requests"] = 0
                if model:
                    basis["equipment_model"] = model
        elif context == "similar":
            reference = next((p for p in products if p["productId"] == product_id), None)
            if reference is None:
                raise NotFound()
            need = Need()
            basis["product_id"] = product_id
        else:
            raise Conflict("UNKNOWN_CONTEXT", "contexte inconnu")
        basis["category"] = category
        # pré-sélection sur le catalogue (aucun appel réseau) puis stock des seuls candidats : l'éligibilité réelle est revérifiée par la fonction pure
        models = set(need.models) | ({norm(c["equipmentModel"]) for c in reference.get("compatibility", [])} if reference else set())
        def prefilter(p: dict) -> bool:
            if p.get("status") != "ACTIVE" or p.get("lifecycle") != "PUBLISHED":
                return False
            if reference is not None and p["productId"] == reference["productId"]:
                return False
            if models and not any(norm(c["equipmentModel"]) in models for c in p.get("compatibility", [])):
                return False
            cat = category or (reference.get("category") if reference else None)
            return not cat or p.get("category") == cat
        candidates = [p for p in products if prefilter(p)]
        truncated = len(candidates) > self.MAX_UNIT_LOOKUPS
        candidates = candidates[: self.MAX_UNIT_LOOKUPS]
        units = self.n.certified_units(p["productId"] for p in candidates)
        with self.repo.connection() as c:
            counts = self.repo.accepted_counts(c)
        out = recommend_parts(context, need, candidates, units, popularity_signal(counts), min(limit, MAX_LIMIT), reference=reference)
        out["basis"] = basis
        if truncated:
            out.setdefault("limits", []).append(f"examen limité aux {self.MAX_UNIT_LOOKUPS} premiers candidats du catalogue")
        return out

    # ---- aide à la décision (A5, A8) : réservée au personnel -------------------------------------------------------------------
    UNMET_STATES = ("SUBMITTED", "MATCHED", "NO_MATCH")   # demandes qui attendent encore une pièce (ACCEPTED : déjà servie)

    def _open_demands(self) -> list[Demand]:
        with self.repo.connection() as c:
            rows = self.repo.demand_rows(c, self.UNMET_STATES)
        return [Demand(id=str(r["id"]), equipment_model=r["equipment_model"], category=r["category"], budget_cents=r["budget_cents"], created_at=r["created_at"],
                       label=r["requester_label"] or "", additional_categories=tuple(r["additional_categories"] or ())) for r in rows]

    def purchase_plan(self, v: Viewer, budget_cents: int, cost_ratio: float, multipart: bool = False) -> dict:
        if not v.is_staff:
            raise PermissionError("réservé au personnel")
        demands = self._open_demands()
        products = self.n.products()
        wanted = {p["productId"] for p in products if any(c["equipmentModel"] for c in p.get("compatibility", []))}
        available = {pid: len(units) for pid, units in self.n.certified_units(wanted).items()} if demands else {}
        planner = plan_purchases_multipart if multipart else plan_purchases
        out = planner(demands, products, available, budget_cents, datetime.now(timezone.utc), cost_ratio)
        out["generated_at"] = datetime.now(timezone.utc).isoformat()
        return out

    def forecast(self, v: Viewer, weeks: int) -> dict:
        if not v.is_staff:
            raise PermissionError("réservé au personnel")
        products = self.n.products()
        category_of = {p["productId"]: p["category"] for p in products}
        unmet: dict[str, int] = {}
        for d in self._open_demands():
            cat = infer_category(d, products)
            if cat:
                unmet[cat] = unmet.get(cat, 0) + 1
        today = datetime.now(timezone.utc).date()
        first = week_start(today) - timedelta(days=7 * weeks)       # premier lundi de la fenêtre (voir weekly_demand)
        out = build_forecast(self.n.consumed_since(datetime(first.year, first.month, first.day, tzinfo=timezone.utc)), category_of, unmet, today, weeks)
        out["generated_at"] = datetime.now(timezone.utc).isoformat()
        return out

    def _reconcile(self, rid: uuid.UUID, v: Viewer) -> None:
        """Une demande ACCEPTED dont l'exemplaire a été rendu au stock (expiration, libération manuelle) redevient MATCHED : jamais d'acceptation fantôme."""
        with self.repo.connection() as c:
            p = self.repo.accepted_proposal(c, rid)
        if not p:
            return
        try:
            unit = self.n.unit(str(p["unit_id"]))
        except Upstream:
            return  # inventaire injoignable : on ne modifie rien sur une information absente
        if unit and unit["status"] in ("RESERVED", "INSTALLED"):
            return
        with self.repo.connection() as c, c.transaction():
            cur = self.repo.request_status_for_update(c, rid)
            if cur["status"] != "ACCEPTED":
                return
            self.repo.mark_unavailable(c, p["id"])
            self.repo.set_status(c, rid, "MATCHED")
            self.repo.history(c, rid, "RESERVATION_LOST", "ACCEPTED", "MATCHED", "système", {"unit_status": unit["status"] if unit else "inconnu"})
            self.repo.outbox(c, "repair.matched", rid, {"status": "MATCHED", "reason": "RESERVATION_LOST"})

    # ---- décisions utilisateur -----------------------------------------------------------------------------------
    def _decider(self, v: Viewer) -> None:
        if v.is_staff and not v.can_decide:
            raise PermissionError()  # logistics / analyst : lecture seule sur les décisions client

    def _already_accepted(self, c, rid: uuid.UUID, pid: uuid.UUID) -> bool:
        """La même décision est déjà enregistrée (double clic, renvoi) : on la rejoue, et surtout on ne rend pas son exemplaire."""
        acc = self.repo.accepted_proposal(c, rid)
        return acc is not None and acc["id"] == pid

    def accept(self, rid: uuid.UUID, pid: uuid.UUID, v: Viewer, idem_key: str, cid: str) -> dict:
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
        try:  # 1. réservation de l'exemplaire (idempotente : même clé + même exemplaire + même réparation = même résultat)
            unit = self.n.reserve_unit(str(prop["unit_id"]), str(rid), f"accept-{pid}")
        except Refused as e:
            if e.status == 409:
                with self.repo.connection() as c:
                    if self._already_accepted(c, rid, pid):
                        return self.detail(rid, v)
                with self.repo.connection() as c, c.transaction():
                    self.repo.mark_unavailable_if_proposed(c, pid)
                    self.repo.history(c, rid, "PROPOSAL_UNAVAILABLE", row["status"], row["status"], v.username, {"proposal_id": str(pid), "code": e.code})
                raise Conflict("PROPOSAL_UNAVAILABLE", "cet exemplaire vient d'être attribué à quelqu'un d'autre ou n'est plus disponible : relancez la recherche pour obtenir de nouvelles propositions") from e
            raise
        # 2. décision enregistrée (si une autre décision a gagné entre-temps, on rend l'exemplaire)
        try:
            with self.repo.connection() as c, c.transaction():
                cur = self._load(c, rid, v, lock=True)
                if not self._already_accepted(c, rid, pid):
                    if cur["status"] != "MATCHED":
                        raise Conflict("INVALID_STATE", f"la demande a changé entre-temps (« {cur['status']} »)")
                    self.repo.accept_proposal(c, pid, unit["reservation_id"])
                    self.repo.supersede_other_proposals(c, rid, pid)
                    self.repo.set_status(c, rid, "ACCEPTED")
                    self.repo.history(c, rid, "ACCEPTED", "MATCHED", "ACCEPTED", v.username, {"proposal_id": str(pid), "unit_serial": prop["unit_serial"], "on_behalf": row["created_by"] != v.sub})
                    self.repo.outbox(c, "repair.accepted", rid, {"proposal_id": str(pid), "product_id": prop["product_id"], "unit_id": str(prop["unit_id"]), "grade": prop["grade"]}, cid)
        except Conflict:
            try:
                self.n.release_unit(str(prop["unit_id"]), "ACCEPTANCE_LOST_RACE")
            except (Upstream, Refused):
                log.error("exemplaire à libérer manuellement", extra={"unit_id": str(prop["unit_id"]), "repair_id": str(rid)})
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
            acc = self.repo.accepted_proposal(c, rid)
        if row["status"] == "CANCELLED":
            return self.detail(rid, v)
        if row["status"] not in OPEN_STATES:
            raise Conflict("INVALID_STATE", f"annulation impossible : demande « {row['status']} »")
        if acc:  # on rend l'exemplaire D'ABORD : si l'inventaire est injoignable, la demande n'est pas annulée (nouvelle tentative possible)
            try:
                self.n.release_unit(str(acc["unit_id"]), "REPAIR_CANCELLED")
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
        if not (v.roles & CAN_COMPLETE):
            raise PermissionError()
        with self.repo.connection() as c:
            row = self._load(c, rid, v)
            acc = self.repo.accepted_proposal(c, rid)
        if row["status"] == "COMPLETED":
            return self.detail(rid, v)
        if row["status"] != "ACCEPTED" or not acc:
            raise Conflict("INVALID_STATE", f"clôture impossible : demande « {row['status']} »")
        target = (installed_on or f"{row['equipment_model']}" + (f" n° {row['equipment_serial']}" if row["equipment_serial"] else "")).strip()
        try:
            self.n.install_unit(str(acc["unit_id"]), str(rid), target)  # la pièce sort du stock : l'exemplaire est INSTALLED sur cet équipement
        except Refused as e:
            raise Conflict("INSTALLATION_REFUSED", f"l'inventaire refuse l'installation : {e.message}") from e
        with self.repo.connection() as c, c.transaction():
            cur = self._load(c, rid, v, lock=True)
            if cur["status"] == "COMPLETED":    # double envoi simultané : ni second historique ni second événement
                return self._view(c, cur, v)
            if cur["status"] != "ACCEPTED":
                raise Conflict("INVALID_STATE", f"la demande a changé entre-temps (« {cur['status']} »)")
            self.repo.set_completed(c, rid)
            self.repo.history(c, rid, "COMPLETED", cur["status"], "COMPLETED", v.username, {"installed_on": target, "unit_serial": acc["unit_serial"]})
            self.repo.outbox(c, "repair.completed", rid, {"product_id": acc["product_id"], "unit_id": str(acc["unit_id"])}, cid)
        return self.detail(rid, v)

    # ---- modèles d'équipement connus (issus du catalogue : rien d'inventé) -------------------------------------------
    def equipment_models(self) -> list[dict]:
        seen: dict[str, dict] = {}
        for p in self.n.products():
            for c in p["compatibility"]:
                key = " ".join(c["equipmentModel"].split()).casefold()
                e = seen.setdefault(key, {"model": " ".join(c["equipmentModel"].split()), "products": 0, "validated": 0})
                e["products"] += 1
                e["validated"] += 1 if c["validated"] else 0
        return sorted(seen.values(), key=lambda e: e["model"].casefold())

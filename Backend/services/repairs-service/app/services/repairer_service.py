"""Réparateurs partenaires (B2B) : fiches, disponibilité, rapprochement d'un dossier de réparation avec un réparateur du bon domaine, contact et suivi jusqu'à la fin (ADR-044).

Le personnel (administration, commercial) tient l'annuaire et enregistre la réponse du réparateur ; le client voit seulement l'avancement de SON dossier et, une fois l'intervention
acceptée, les coordonnées de contact. Aucune écriture hors de la base du service : pas d'événement Kafka, pas d'appel à un autre service."""
from __future__ import annotations

import uuid
from typing import Any

import psycopg

from ..clients.mailer import Mailer
from ..core import metrics as M
from ..exceptions import Conflict, NotFound
from ..repositories.repair_repository import RepairRepository
from ..schemas.repair import ASSIGNMENT_TRANSITIONS
from ..security.viewer import Viewer
from .repair_service import iso
from .visibility import load_visible

OPEN = ("CONTACTED", "ACCEPTED", "IN_PROGRESS")
EVENT = {"ACCEPTED": "REPAIRER_ACCEPTED", "DECLINED": "REPAIRER_DECLINED", "IN_PROGRESS": "REPAIRER_STARTED", "COMPLETED": "REPAIRER_COMPLETED", "CANCELLED": "REPAIRER_CANCELLED"}
CLOSED_REQUEST = ("COMPLETED", "CANCELLED")


def public_view(r: dict) -> dict:
    """Ce qu'un client voit d'un réparateur : de quoi choisir, jamais ses coordonnées."""
    return {"id": str(r["id"]), "name": r["name"], "city": r["city"], "country": r["country"], "sectors": list(r["sectors"]), "categories": list(r["categories"]),
            "specialties": r["specialties"], "certifications": r["certifications"], "availability": r["availability"]}


def staff_view(r: dict) -> dict:
    return {**public_view(r), "contact_name": r["contact_name"], "email": r["email"], "phone": r["phone"], "max_open_jobs": r["max_open_jobs"], "open_jobs": int(r.get("open_jobs") or 0),
            "active": r["active"], "synthetic": r["synthetic"], "version": r["version"], "updated_at": iso(r["updated_at"])}


def rank(request: dict, r: dict) -> tuple[bool, int, list[str], list[str]]:
    """(éligible, score, raisons, motifs d'exclusion) d'un réparateur pour un dossier. Éligible = actif, disponible, sous sa charge maximale, domaine compatible."""
    why_not: list[str] = []
    if not r["active"]:
        why_not.append("fiche désactivée")
    if r["availability"] == "UNAVAILABLE":
        why_not.append("indisponible")
    if int(r.get("open_jobs") or 0) >= r["max_open_jobs"]:
        why_not.append(f"charge maximale atteinte ({r['max_open_jobs']} interventions)")
    sector, category = request.get("sector"), request.get("category")
    if sector and sector not in r["sectors"]:
        why_not.append(f"ne traite pas le secteur {sector}")
    if category and r["categories"] and category not in r["categories"]:
        why_not.append(f"ne traite pas les équipements de catégorie {category}")
    score, reasons = 0, []
    if sector and sector in r["sectors"]:
        score += 50
        reasons.append(f"secteur {sector} couvert")
    if category and category in r["categories"]:
        score += 30
        reasons.append(f"catégorie {category} traitée")
    elif category and not r["categories"]:
        score += 10
        reasons.append("toutes catégories")
    if r["availability"] == "AVAILABLE":
        score += 10
        reasons.append("disponible")
    elif r["availability"] == "LIMITED":
        reasons.append("disponibilité limitée")
    free = max(r["max_open_jobs"] - int(r.get("open_jobs") or 0), 0)
    score += min(free, 10)
    reasons.append(f"{free} place(s) libre(s)")
    return (not why_not, score, reasons, why_not)


class RepairerService:
    def __init__(self, repo: RepairRepository, mailer: Mailer | None = None):
        self.repo, self.mailer = repo, mailer

    @staticmethod
    def _writer(v: Viewer) -> None:
        if not v.can_decide:
            raise PermissionError

    # ---- annuaire --------------------------------------------------------------------------------------------------------------------------------
    def list(self, v: Viewer, sector: str | None, category: str | None, availability: str | None, active: bool | None, q: str | None, page: int, page_size: int) -> dict:
        where, params = ["TRUE"], []
        if not v.is_staff:                       # un client ne voit que les réparateurs réellement joignables
            where += ["r.active", "r.availability <> 'UNAVAILABLE'"]
        elif active is not None:
            where.append("r.active = %s")
            params.append(active)
        if sector:
            where.append("%s = ANY(r.sectors)")
            params.append(sector)
        if category:
            where.append("(%s = ANY(r.categories) OR cardinality(r.categories) = 0)")
            params.append(category)
        if availability and v.is_staff:
            where.append("r.availability = %s")
            params.append(availability)
        if q:
            where.append("(r.name ILIKE %s OR r.city ILIKE %s OR r.specialties ILIKE %s)")
            params += [f"%{q}%"] * 3
        with self.repo.connection() as c:
            total, rows = self.repo.repairers(c, " AND ".join(where), params, page_size, (page - 1) * page_size)
        view = staff_view if v.is_staff else public_view
        return {"items": [view(r) for r in rows], "total": total, "page": page, "page_size": page_size}

    def get(self, v: Viewer, rid: uuid.UUID) -> dict:
        with self.repo.connection() as c:
            r = self.repo.find_repairer(c, rid)
        if r is None or not v.is_staff:
            raise NotFound()
        return staff_view(r)

    def upsert(self, v: Viewer, rid: uuid.UUID, body: dict) -> tuple[int, dict]:
        self._writer(v)
        try:
            with self.repo.connection() as c, c.transaction():
                created = self.repo.upsert_repairer(c, rid, body)["created"]
                row = self.repo.find_repairer(c, rid)
        except psycopg.errors.UniqueViolation as e:
            raise Conflict("REPAIRER_NAME_TAKEN", "un réparateur porte déjà ce nom") from e
        M.REPAIRER_ACTIONS.labels("created" if created else "updated").inc()
        return (201 if created else 200), staff_view(row)

    def set_availability(self, v: Viewer, rid: uuid.UUID, availability: str) -> dict:
        self._writer(v)
        with self.repo.connection() as c, c.transaction():
            if self.repo.set_repairer_availability(c, rid, availability) is None:
                raise NotFound()
            row = self.repo.find_repairer(c, rid)
        M.REPAIRER_ACTIONS.labels("availability").inc()
        return staff_view(row)

    # ---- rapprochement ---------------------------------------------------------------------------------------------------------------------------
    def suggestions(self, v: Viewer, request_id: uuid.UUID) -> dict:
        if not v.is_staff:
            raise NotFound()
        with self.repo.connection() as c:
            request = load_visible(self.repo, c, request_id, v)
            rows = self.repo.candidate_repairers(c)
            current = self.repo.active_assignment(c, request_id)
        eligible, excluded = [], []
        for r in rows:
            ok, score, reasons, why_not = rank(request, r)
            (eligible if ok else excluded).append({"repairer": staff_view(r), "score": score, "reasons": reasons, "excluded_because": why_not})
        eligible.sort(key=lambda e: (-e["score"], e["repairer"]["name"]))
        return {"request_id": str(request_id), "sector": request.get("sector"), "category": request.get("category"), "suggestions": eligible,
                "excluded": [e for e in excluded if e["repairer"]["active"]][:20], "active_assignment_id": str(current["id"]) if current else None}

    # ---- contact et suivi ------------------------------------------------------------------------------------------------------------------------
    def assign(self, v: Viewer, request_id: uuid.UUID, repairer_id: uuid.UUID, note: str | None, cid: str) -> tuple[int, dict]:
        """Contacte un réparateur pour ce dossier. Rejouable : le même réparateur déjà contacté renvoie la même intervention ; un autre réparateur actif est un conflit."""
        self._writer(v)
        mail = None
        with self.repo.connection() as c, c.transaction():
            request = load_visible(self.repo, c, request_id, v, lock=True)
            if request["status"] in CLOSED_REQUEST:
                raise Conflict("REQUEST_CLOSED", "ce dossier est terminé ou annulé")
            repairer = self.repo.find_repairer(c, repairer_id)
            if repairer is None:
                raise NotFound()
            active = self.repo.active_assignment(c, request_id, lock=True)
            if active:
                if str(active["repairer_id"]) == str(repairer_id):
                    return 200, self._assignment_view(c, request_id, v)
                raise Conflict("ASSIGNMENT_ACTIVE", f"{active['repairer_name']} est déjà en charge de ce dossier : annulez ou clôturez cette intervention d'abord")
            ok, _, _, why_not = rank(request, repairer)
            if not ok:
                raise Conflict("REPAIRER_NOT_AVAILABLE", "ce réparateur ne peut pas être contacté : " + ", ".join(why_not))
            aid = uuid.uuid4()
            self.repo.insert_assignment(c, aid, request_id, repairer_id, note, v.username, False)
            self.repo.history(c, request_id, "REPAIRER_CONTACTED", request["status"], request["status"], v.username,
                              {"assignment_id": str(aid), "repairer_id": str(repairer_id), "repairer": repairer["name"], "note": note})
            mail = (repairer, request)
        notified = False
        if mail and self.mailer:
            repairer, request = mail
            notified = self.mailer.send(repairer["email"], f"[ReLoop] Demande d'intervention : {request['equipment_model']}", self._mail_body(repairer, request, note))
            if notified:
                with self.repo.connection() as c, c.transaction():
                    c.execute("UPDATE repair_assignments SET repairer_notified = TRUE WHERE id = %s", (aid,))
        M.REPAIRER_ACTIONS.labels("contacted").inc()
        with self.repo.connection() as c:
            return 201, self._assignment_view(c, request_id, v)

    def transition(self, v: Viewer, request_id: uuid.UUID, status: str, note: str | None, cid: str) -> dict:
        self._writer(v)
        with self.repo.connection() as c, c.transaction():
            request = load_visible(self.repo, c, request_id, v, lock=True)
            current = self.repo.active_assignment(c, request_id, lock=True)
            if current is None:
                latest = self.repo.latest_assignment(c, request_id)
                if latest and latest["status"] == status:                  # rejeu : déjà dans l'état demandé
                    return self._assignment_view(c, request_id, v)
                raise Conflict("NO_ACTIVE_ASSIGNMENT", "aucun réparateur n'est en charge de ce dossier")
            if current["status"] == status:
                return self._assignment_view(c, request_id, v)
            if status not in ASSIGNMENT_TRANSITIONS.get(current["status"], ()):
                raise Conflict("INVALID_TRANSITION", f"de {current['status']} on peut passer à : {', '.join(ASSIGNMENT_TRANSITIONS.get(current['status'], ())) or 'rien'}")
            self.repo.set_assignment_status(c, current["id"], status, note)
            self.repo.history(c, request_id, EVENT[status], request["status"], request["status"], v.username,
                              {"assignment_id": str(current["id"]), "repairer_id": str(current["repairer_id"]), "repairer": current["repairer_name"], "note": note})
            M.REPAIRER_ACTIONS.labels(status.lower()).inc()
            return self._assignment_view(c, request_id, v)

    # ---- lecture ---------------------------------------------------------------------------------------------------------------------------------
    def _assignment_view(self, c, request_id: uuid.UUID, v: Viewer) -> dict:
        return assignment_of(self.repo, c, request_id, v) or {}

    @staticmethod
    def _mail_body(repairer: dict, request: dict, note: str | None) -> str:
        lines = [f"Bonjour {repairer['contact_name'] or repairer['name']},", "",
                 "ReLoop Market vous propose une intervention de réparation :",
                 f"  Équipement : {request['equipment_model']}" + (f" (n° de série {request['equipment_serial']})" if request.get("equipment_serial") else ""),
                 f"  Secteur : {request.get('sector') or 'non précisé'} ; catégorie : {request.get('category') or 'non précisée'}",
                 f"  Symptôme : {request['symptom']}", f"  Urgence : {request['urgency']}" + (f" ; échéance : {request['due_date']}" if request.get("due_date") else "")]
        if note:
            lines += ["", f"Message de l'équipe : {note}"]
        lines += ["", "Merci de répondre à l'équipe ReLoop pour confirmer votre disponibilité.", "", "— ReLoop Market (message de démonstration, boîte de capture)"]
        return "\n".join(lines)


def assignment_of(repo: RepairRepository, c, request_id: uuid.UUID, v: Viewer) -> dict[str, Any] | None:
    """Intervention en cours (ou la dernière) d'un dossier. Client : nom, ville, secteurs et avancement ; coordonnées seulement une fois l'intervention acceptée."""
    a = repo.latest_assignment(c, request_id)
    if a is None:
        return None
    out: dict[str, Any] = {"id": str(a["id"]), "status": a["status"], "updated_at": iso(a["updated_at"]), "created_at": iso(a["created_at"]),
                           "repairer": {"id": str(a["repairer_id"]), "name": a["repairer_name"], "city": a["repairer_city"], "country": a["repairer_country"], "sectors": list(a["repairer_sectors"])}}
    shared = a["status"] in ("ACCEPTED", "IN_PROGRESS", "COMPLETED")
    if v.is_staff:
        out.update({"note": a["note"], "created_by": a["created_by"], "repairer_notified": a["repairer_notified"]})
        out["repairer"].update({"contact_name": a["contact_name"], "email": a["email"], "phone": a["phone"]})
    elif shared:
        out["repairer"].update({"contact_name": a["contact_name"], "phone": a["phone"]})
    return out

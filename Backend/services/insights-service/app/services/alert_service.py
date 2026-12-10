"""Cas d'usage du centre d'alertes (ADR-033). Règles : la CONDITION (active/résolue) vient du moteur et n'est jamais modifiée ici ; le TRAITEMENT (acquitter, affecter, différer, commenter) est humain,
tracé dans l'historique avec l'acteur et son rôle, et ne répare rien ; la fermeture manuelle d'une condition encore active est une dérogation réservée à l'administration, motivée et visible.
Chaque action est rejouable (l'état déjà atteint est renvoyé) ; les droits sont revérifiés pour CHAQUE incident (type) et jamais déduits de l'interface."""
from __future__ import annotations

from typing import Any

from ..exceptions import Conflict, Forbidden, Invalid, NotFound
from ..repositories.alert_repository import AlertRepository
from ..security import Principal
from . import alert_rules as rules


def _iso(v: Any) -> Any:
    return v.isoformat() if hasattr(v, "isoformat") else v


class AlertService:
    def __init__(self, repo: AlertRepository):
        self.repo = repo

    # ---- droits ------------------------------------------------------------------------------------------------------------------------------
    def _readable(self, p: Principal) -> list[str]:
        types = rules.readable_types(p.roles)
        if not types:
            raise Forbidden("droits insuffisants")
        return types

    def _visible(self, p: Principal, row: dict | None) -> dict:
        """Un incident d'un type que ce rôle ne voit pas est « introuvable » (404), pas « interdit »."""
        if row is None or row["alert_type"] not in self._readable(p):
            raise NotFound("alerte introuvable")
        return row

    def _handler(self, p: Principal, row: dict) -> None:
        if not rules.can_handle(p.roles, row["alert_type"]):
            raise Forbidden("le traitement de ce type d'alerte est réservé à l'équipe responsable")

    @staticmethod
    def _role(p: Principal) -> str:
        for r in ("admin", "logistics", "analyst"):
            if r in p.roles:
                return r
        return sorted(p.roles)[0] if p.roles else "unknown"

    # ---- lecture -----------------------------------------------------------------------------------------------------------------------------
    def view(self, row: dict, p: Principal) -> dict:
        return {
            "id": row["id"], "reference": f"ALERT-{row['id']}", "alert_key": row["alert_key"], "type": row["alert_type"], "severity": row["severity"], "subject": row["subject"], "message": row["message"],
            "engine": row["engine"], "event_time": _iso(row["event_time"]), "opened_at": _iso(row["opened_at"]), "last_occurrence_at": _iso(row["last_occurrence_at"]), "occurrences": row["occurrences"],
            "condition": rules.condition(row["resolved_at"]), "resolved_at": _iso(row["resolved_at"]),
            "handling": rules.effective_handling(row["handling_state"], row["deferred_until"]), "assignee": row["assignee"], "team": row["team"], "deferred_until": _iso(row["deferred_until"]),
            "dismissed": ({"by": row["dismissed_by"], "reason": row["dismissed_reason"], "at": _iso(row["dismissed_at"]), "while_condition_active": row["dismissed_while_active"]}
                          if row["dismissed_at"] else None),
            "reminders_sent": row["reminders_sent"], "related": rules.related(row["alert_type"], row["subject"]),
            "can_handle": rules.can_handle(p.roles, row["alert_type"]), "can_override": rules.can_override(p.roles),
        }

    def list(self, p: Principal, state: str | None, handling: str | None, alert_type: str | None, severity: str | None, q: str | None, page: int, size: int) -> dict:
        types = self._readable(p)
        if alert_type and alert_type not in types:
            raise NotFound("type d'alerte introuvable")
        rows, total = self.repo.page(types, state, handling, alert_type, severity, q, page, size)
        return {"items": [self.view(r, p) for r in rows], "total": total, "page": page, "page_size": size, "counters": self.repo.counters(types)}

    def detail(self, p: Principal, incident_id: int) -> dict:
        row = self._visible(p, self.repo.find(incident_id))
        out = self.view(row, p)
        out["events"] = [{"id": e["id"], "kind": e["kind"], "actor": e["actor"] if e["actor_role"] != "system" else "moteur", "actor_role": e["actor_role"], "comment": e["comment"],
                          "detail": e["detail"], "occurred_at": _iso(e["occurred_at"])} for e in self.repo.events(incident_id)]
        # l'historique des e-mails (destinataires) est réservé à l'équipe qui traite ; l'analyse ne voit ni les adresses ni l'état d'envoi
        out["notifications"] = ([{"id": n["id"], "transition": n["transition"], "team": n["team"], "recipient": n["recipient"], "status": n["status"], "attempts": n["attempts"],
                                  "last_error": n["last_error"], "transport": n["transport"], "created_at": _iso(n["created_at"]), "sent_at": _iso(n["sent_at"])}
                                 for n in self.repo.notifications(incident_id)] if rules.can_handle(p.roles, row["alert_type"]) else None)
        return out

    # ---- traitement (actions humaines) -------------------------------------------------------------------------------------------------------
    def _open(self, row: dict) -> None:
        if row["resolved_at"] is not None:
            raise Conflict("la condition est déjà résolue : plus rien à traiter (un commentaire reste possible)")

    def acknowledge(self, p: Principal, incident_id: int) -> dict:
        with self.repo.tx() as c:
            row = self._visible(p, self.repo.lock(c, incident_id)); self._handler(p, row); self._open(row)
            if rules.effective_handling(row["handling_state"], row["deferred_until"]) in ("ACKNOWLEDGED", "ASSIGNED"):
                pass                                                                   # rejeu : déjà pris en compte (un incident affecté l'est déjà)
            else:
                self.repo.set_handling(c, incident_id, "ACKNOWLEDGED", row["assignee"], row["team"])
                self.repo.event(c, incident_id, "ACKNOWLEDGED", p.subject, self._role(p))
        return self.detail(p, incident_id)

    def assign(self, p: Principal, incident_id: int, assignee: str | None, team: str | None) -> dict:
        if not assignee and not team:
            raise Invalid("indiquez une personne ou une équipe")
        with self.repo.tx() as c:
            row = self._visible(p, self.repo.lock(c, incident_id)); self._handler(p, row); self._open(row)
            if row["handling_state"] == "ASSIGNED" and row["assignee"] == assignee and row["team"] == team:
                pass                                                                   # rejeu
            else:
                self.repo.set_handling(c, incident_id, "ASSIGNED", assignee, team)
                self.repo.event(c, incident_id, "ASSIGNED", p.subject, self._role(p), None, {"assignee": assignee, "team": team, "previous": {"assignee": row["assignee"], "team": row["team"]}})
        return self.detail(p, incident_id)

    def comment(self, p: Principal, incident_id: int, text: str, key: str | None = None) -> dict:
        """Un commentaire est un acte distinct ; rejoué avec la MÊME clé d'idempotence il n'est enregistré qu'une fois."""
        with self.repo.tx() as c:
            row = self._visible(p, self.repo.lock(c, incident_id)); self._handler(p, row)
            if key is None or not self.repo.comment_key_used(c, incident_id, p.subject, key):
                self.repo.event(c, incident_id, "COMMENTED", p.subject, self._role(p), text.strip(), {"idempotency_key": key} if key else {})
        return self.detail(p, incident_id)

    def defer(self, p: Principal, incident_id: int, until, reason: str) -> dict:
        why = rules.validate_deferral(until)
        if why:
            raise Invalid(why)
        with self.repo.tx() as c:
            row = self._visible(p, self.repo.lock(c, incident_id)); self._handler(p, row); self._open(row)
            if row["handling_state"] == "DEFERRED" and row["deferred_until"] == until:
                pass                                                                   # rejeu
            else:
                self.repo.set_handling(c, incident_id, "DEFERRED", row["assignee"], row["team"], until)
                self.repo.event(c, incident_id, "DEFERRED", p.subject, self._role(p), reason.strip(), {"until": until.isoformat()})
        return self.detail(p, incident_id)

    def dismiss(self, p: Principal, incident_id: int, reason: str) -> dict:
        """Fermeture manuelle : DÉROGATION de l'administration. Quand la condition est encore active, l'alerte RESTE visible comme condition active, marquée « écartée » avec son motif."""
        with self.repo.tx() as c:
            row = self._visible(p, self.repo.lock(c, incident_id)); self._handler(p, row)
            if not rules.can_override(p.roles):
                raise Forbidden("écarter une alerte dont la condition est encore active est une dérogation réservée à l'administration")
            if row["dismissed_at"] is None:
                active = row["resolved_at"] is None
                self.repo.dismiss(c, incident_id, p.subject, reason.strip(), active)
                self.repo.event(c, incident_id, "DISMISSED", p.subject, self._role(p), reason.strip(), {"while_condition_active": active})
        return self.detail(p, incident_id)

    # ---- abonnements (administration) --------------------------------------------------------------------------------------------------------
    @staticmethod
    def _sub(r: dict) -> dict:
        return {"id": r["id"], "team": r["team"], "email": r["email"], "alert_types": r["alert_types"], "min_severity": r["min_severity"], "notify_resolution": r["notify_resolution"],
                "remind_after_min": r["remind_after_min"], "active": r["active"], "synthetic": r["is_synthetic"], "created_by": r["created_by"], "created_at": _iso(r["created_at"])}

    def subscriptions(self) -> list[dict]:
        return [self._sub(r) for r in self.repo.subscriptions()]

    def subscribe(self, p: Principal, body) -> dict:
        with self.repo.tx() as c:
            row = self.repo.add_subscription(c, body.team, body.email.strip(), list(body.alert_types) if body.alert_types else None, body.min_severity, body.notify_resolution,
                                             body.remind_after_min, p.subject)
        if row is None:
            raise Conflict("cette adresse est déjà abonnée pour cette équipe")
        return self._sub(row)

    def set_active(self, sub_id: int, active: bool) -> dict:
        with self.repo.tx() as c:
            row = self.repo.set_subscription_active(c, sub_id, active)
        if row is None:
            raise NotFound("abonnement introuvable")
        return self._sub(row)

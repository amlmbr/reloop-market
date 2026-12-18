"""Cas d'usage des rapports hebdomadaires du chiffre d'affaires (ADR-035). Droits : l'administration et l'analyse LISENT et téléchargent ; seule l'administration RELANCE.
Le chiffre d'affaires n'est visible d'aucun autre rôle (logistique, commercial, client, livreur : 403). Un rapport n'est jamais modifié ici : une relance enregistre une demande
que le pipeline traite ; si les chiffres sont identiques, aucune révision n'est créée."""
from __future__ import annotations

from datetime import date
from typing import Any

from ..exceptions import Forbidden, Invalid, NotFound
from ..repositories.report_repository import ReportRepository
from ..security import Principal
from . import report_periods, monthly_revenue

READ_ROLES = ("admin", "analyst")
RUN_ROLES = ("admin",)
FORMATS = ("pdf", "csv", "xlsx")


def _iso(v: Any) -> Any:
    return v.isoformat() if hasattr(v, "isoformat") else v


class ReportService:
    def __init__(self, repo: ReportRepository):
        self.repo = repo

    @staticmethod
    def _require(p: Principal, *roles: str, message: str) -> None:
        if not p.has_any(*roles):
            raise Forbidden(message)

    @staticmethod
    def summary(r: dict) -> dict:
        return {"id": r["id"], "week_start": _iso(r["week_start"]), "week_label": r["week_label"], "revision": r["revision"], "status": r["status"], "currency": r["currency"],
                "gross_paid_cents": r["gross_paid_cents"], "refunds_cents": r["refunds_cents"], "net_cash_cents": r["net_cash_cents"], "sales_cents": r["sales_cents"],
                "paid_orders": r["paid_orders"], "created_orders": r["created_orders"], "avg_basket_cents": r["avg_basket_cents"], "declined_attempts": r["declined_attempts"],
                "computed_at": _iso(r["computed_at"]), "last_checked_at": _iso(r["last_checked_at"]), "trigger": r["trigger_kind"], "requested_by": r["requested_by"],
                "supersedes_id": r["supersedes_id"], "run_id": r["run_id"], "calc_version": r["calc_version"], "curated_version": r["curated_version"],
                "data_fresh_until": _iso(r["data_fresh_until"]), "period_start": _iso(r["period_start"]), "period_end": _iso(r["period_end"]), "tz": r["tz"],
                "formats": list(r["formats"])}

    def list(self, p: Principal, current_only: bool, page: int, page_size: int) -> dict:
        self._require(p, *READ_ROLES, message="les rapports de chiffre d'affaires sont réservés à l'administration et à l'analyse")
        rows, total = self.repo.list_reports(current_only, page_size, (page - 1) * page_size)
        return {"items": [self.summary(r) for r in rows], "total": total, "page": page, "page_size": page_size}

    def detail(self, p: Principal, report_id: int) -> dict:
        self._require(p, *READ_ROLES, message="les rapports de chiffre d'affaires sont réservés à l'administration et à l'analyse")
        r = self.repo.get_report(report_id)
        if r is None:
            raise NotFound("rapport introuvable")
        out = self.summary(r)
        out.update(detail=r["detail"], change_summary=r["change_summary"], fingerprint=r["fingerprint"],
                   revisions=[{"id": x["id"], "revision": x["revision"], "status": x["status"], "computed_at": _iso(x["computed_at"])} for x in self.repo.revisions_of(r["week_start"])])
        if p.has_any(*RUN_ROLES):                       # adresses et états d'envoi : administration seulement (comme pour les alertes)
            out["notifications"] = [{**n, "sent_at": _iso(n["sent_at"])} for n in self.repo.notifications(report_id)]
        return out

    def download(self, p: Principal, report_id: int, fmt: str) -> dict:
        self._require(p, *READ_ROLES, message="les rapports de chiffre d'affaires sont réservés à l'administration et à l'analyse")
        if fmt not in FORMATS:
            raise Invalid(f"format : {', '.join(FORMATS)}")
        f = self.repo.get_file(report_id, fmt)
        if f is None:
            raise NotFound("fichier introuvable pour ce rapport")
        return f

    def monthly(self, p: Principal, month: str) -> dict:
        self._require(p, *READ_ROLES, message="les rapports de chiffre d'affaires sont réservés à l'administration et à l'analyse")
        try:
            first, last = monthly_revenue.bounds(month)
        except ValueError as e:
            raise Invalid(str(e)) from e
        return monthly_revenue.aggregate(month, self.repo.current_reports_between(first, last))

    def requests(self, p: Principal, limit: int) -> dict:
        self._require(p, *READ_ROLES, message="les rapports de chiffre d'affaires sont réservés à l'administration et à l'analyse")
        return {"items": [{**r, "week_start": _iso(r["week_start"]), "requested_at": _iso(r["requested_at"]), "updated_at": _iso(r["updated_at"])} for r in self.repo.list_requests(limit)]}

    def request_run(self, p: Principal, week: date) -> tuple[dict, bool]:
        self._require(p, *RUN_ROLES, message="seule l'administration peut relancer un rapport")
        monday = report_periods.monday_of(week)
        if not report_periods.is_finished(monday):
            raise Invalid(f"la semaine du {monday.isoformat()} n'est pas terminée : un rapport sur une période en cours serait un montant provisoire présenté comme définitif")
        row, created = self.repo.create_request(monday, p.username or p.subject)
        return {**row, "week_start": _iso(row["week_start"]), "requested_at": _iso(row["requested_at"]), "updated_at": _iso(row["updated_at"])}, created

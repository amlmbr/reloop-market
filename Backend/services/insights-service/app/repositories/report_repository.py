"""Accès SQL aux rapports hebdomadaires (ADR-035). LECTURE des rapports, de leurs fichiers et des demandes ; ÉCRITURE d'une seule chose : l'enregistrement d'une demande de relance.
Un rapport n'est jamais modifié par l'API : il est produit par le pipeline (Spark, Airflow), versionné par révisions."""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from psycopg.errors import UniqueViolation
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

LIST_COLS = ("r.id, r.week_start, r.week_label, r.revision, r.status, r.currency, r.gross_paid_cents, r.refunds_cents, r.net_cash_cents, r.sales_cents, r.paid_orders, "
             "r.created_orders, r.avg_basket_cents, r.declined_attempts, r.computed_at, r.last_checked_at, r.trigger_kind, r.requested_by, r.supersedes_id, r.run_id, "
             "r.calc_version, r.curated_version, r.data_fresh_until, r.period_start, r.period_end, r.tz, "
             "coalesce((SELECT array_agg(f.format ORDER BY f.format) FROM weekly_report_files f WHERE f.report_id = r.id), ARRAY[]::text[]) AS formats")


class ReportRepository:
    def __init__(self, pool: ConnectionPool):
        self.pool = pool

    def _rows(self, sql: str, params: Any = ()) -> list[dict[str, Any]]:
        with self.pool.connection() as c, c.cursor(row_factory=dict_row) as cur:
            cur.execute(sql, params)
            return cur.fetchall()

    def list_reports(self, current_only: bool, limit: int, offset: int) -> tuple[list[dict[str, Any]], int]:
        where = "WHERE r.status = 'CURRENT'" if current_only else ""
        rows = self._rows(f"SELECT {LIST_COLS} FROM weekly_revenue_reports r {where} ORDER BY r.week_start DESC, r.revision DESC LIMIT %s OFFSET %s", (limit, offset))
        total = self._rows(f"SELECT count(*) AS n FROM weekly_revenue_reports r {where}")[0]["n"]
        return rows, total

    def current_reports_between(self, first: date, last: date) -> list[dict[str, Any]]:
        return self._rows("SELECT id, week_start, week_label, revision, currency, detail FROM weekly_revenue_reports WHERE status = 'CURRENT' AND week_start BETWEEN %s AND %s ORDER BY week_start",
                          (first - timedelta(days=6), last))

    def get_report(self, report_id: int) -> dict[str, Any] | None:
        rows = self._rows(f"SELECT {LIST_COLS}, r.detail, r.change_summary, r.fingerprint FROM weekly_revenue_reports r WHERE r.id = %s", (report_id,))
        return rows[0] if rows else None

    def revisions_of(self, week_start: date) -> list[dict[str, Any]]:
        return self._rows("SELECT id, revision, status, computed_at, fingerprint FROM weekly_revenue_reports WHERE week_start = %s ORDER BY revision", (week_start,))

    def notifications(self, report_id: int) -> list[dict[str, Any]]:
        return self._rows("SELECT recipient, kind, status, detail, sent_at FROM weekly_report_notifications WHERE report_id = %s ORDER BY id", (report_id,))

    def get_file(self, report_id: int, fmt: str) -> dict[str, Any] | None:
        rows = self._rows("SELECT filename, content_type, content, sha256, size_bytes FROM weekly_report_files WHERE report_id = %s AND format = %s", (report_id, fmt))
        return rows[0] if rows else None

    def list_requests(self, limit: int) -> list[dict[str, Any]]:
        return self._rows("SELECT id, week_start, requested_by, requested_at, status, dag_run_id, report_id, outcome, updated_at FROM weekly_report_requests ORDER BY id DESC LIMIT %s", (limit,))

    def in_flight_request(self, week_start: date) -> dict[str, Any] | None:
        rows = self._rows("SELECT id, week_start, requested_by, requested_at, status, dag_run_id, report_id, outcome, updated_at FROM weekly_report_requests "
                          "WHERE week_start = %s AND status IN ('PENDING', 'RUNNING')", (week_start,))
        return rows[0] if rows else None

    def create_request(self, week_start: date, requested_by: str) -> tuple[dict[str, Any], bool]:
        """Enregistre la demande ; si une demande est déjà en cours pour cette semaine (index unique), la renvoie SANS en créer une seconde."""
        try:
            with self.pool.connection() as c, c.transaction(), c.cursor(row_factory=dict_row) as cur:
                cur.execute("INSERT INTO weekly_report_requests (week_start, requested_by) VALUES (%s, %s) RETURNING id, week_start, requested_by, requested_at, status, dag_run_id, "
                            "report_id, outcome, updated_at", (week_start, requested_by))
                return cur.fetchone(), True
        except UniqueViolation:
            existing = self.in_flight_request(week_start)
            if existing is None:                       # terminée entre-temps : une nouvelle demande est légitime
                return self.create_request(week_start, requested_by)
            return existing, False

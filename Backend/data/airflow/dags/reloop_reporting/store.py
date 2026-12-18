"""Accès PostgreSQL du rapport hebdomadaire : publication d'une révision, fichiers exportés, demandes de relance, notifications. Rôle : `analytics_writer` (celui du pipeline).

Règles de publication (ADR-035), appliquées dans UNE transaction protégée par un verrou par semaine :
  * aucun rapport pour la semaine            -> révision 1 (CREATED) ;
  * mêmes chiffres (même empreinte)          -> rien n'est créé ni envoyé, seule la date de dernière vérification change (UNCHANGED) ;
  * chiffres différents (correction tardive) -> la révision courante passe à SUPERSEDED, une révision N+1 est créée avec l'écart (REVISED).
Fonctionne avec psycopg 3 (tests, outils) comme avec psycopg2 (image Airflow) : seules les API communes du curseur sont utilisées.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from datetime import date
from typing import Any

from .definitions import change_summary
from .periods import ReportPeriod

HEADLINE = ("gross_paid_cents", "refunds_cents", "net_cash_cents", "sales_cents", "paid_orders", "created_orders", "declined_attempts")


def connect():
    """Connexion avec le rôle du pipeline ; le mot de passe vient de l'environnement, jamais d'un fichier versionné."""
    kwargs = dict(host=os.environ.get("PG_HOST", "postgres"), port=int(os.environ.get("PG_PORT", "5432")), dbname=os.environ.get("PG_DATABASE", "reloop"),
                  user="analytics_writer", password=os.environ["PG_ANALYTICS_WRITER_PASSWORD"])
    try:
        import psycopg
        return psycopg.connect(connect_timeout=10, **kwargs)
    except ImportError:
        import psycopg2
        return psycopg2.connect(connect_timeout=10, **kwargs)


@dataclass(frozen=True)
class PublishResult:
    report_id: int
    revision: int
    outcome: str                      # CREATED, REVISED ou UNCHANGED
    change_summary: dict[str, Any] | None


def _rows(cur) -> list[dict[str, Any]]:
    cols = [c[0] for c in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def publish_report(conn, *, period: ReportPeriod, report: dict[str, Any], run_id: str, trigger_kind: str, requested_by: str | None,
                   curated_version: int, fresh_until, calc_version: str) -> PublishResult:
    with conn.cursor() as cur:
        cur.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (f"weekly-revenue:{period.week_start}",))
        cur.execute("SELECT * FROM weekly_revenue_reports WHERE week_start = %s AND status = 'CURRENT'", (period.week_start,))
        current = (_rows(cur) or [None])[0]
        if current is not None and current["fingerprint"] == report["fingerprint"]:
            cur.execute("UPDATE weekly_revenue_reports SET last_checked_at = now(), last_run_id = %s WHERE id = %s", (run_id, current["id"]))
            conn.commit()
            return PublishResult(current["id"], current["revision"], "UNCHANGED", None)
        revision, summary, supersedes = 1, None, None
        if current is not None:
            revision, supersedes = current["revision"] + 1, current["id"]
            summary = change_summary(current, report)
            cur.execute("UPDATE weekly_revenue_reports SET status = 'SUPERSEDED' WHERE id = %s", (current["id"],))
        cur.execute(
            """INSERT INTO weekly_revenue_reports
                   (week_start, week_label, tz, period_start, period_end, revision, status, currency, gross_paid_cents, refunds_cents, net_cash_cents, sales_cents,
                    paid_orders, created_orders, avg_basket_cents, declined_attempts, detail, fingerprint, calc_version, curated_version, data_fresh_until,
                    run_id, trigger_kind, requested_by, supersedes_id, change_summary, last_run_id)
               VALUES (%s, %s, 'Europe/Paris', %s, %s, %s, 'CURRENT', %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s)
               RETURNING id""",
            (period.week_start, period.label, period.start_utc, period.end_utc, revision, report["currency"], report["gross_paid_cents"], report["refunds_cents"],
             report["net_cash_cents"], report["sales_cents"], report["paid_orders"], report["created_orders"], report["avg_basket_cents"], report["declined_attempts"],
             json.dumps(report["detail"], ensure_ascii=False), report["fingerprint"], calc_version, curated_version, fresh_until, run_id, trigger_kind, requested_by,
             supersedes, json.dumps(summary, ensure_ascii=False) if summary else None, run_id))
        report_id = cur.fetchone()[0]
    conn.commit()
    return PublishResult(report_id, revision, "REVISED" if current is not None else "CREATED", summary)


def load_report(conn, report_id: int) -> dict[str, Any]:
    """Le rapport tel que stocké (en-tête + détail), au format attendu par `exports`."""
    with conn.cursor() as cur:
        cur.execute("SELECT * FROM weekly_revenue_reports WHERE id = %s", (report_id,))
        rows = _rows(cur)
    if not rows:
        raise LookupError(f"rapport {report_id} introuvable")
    r = rows[0]
    if isinstance(r["detail"], str):
        r["detail"] = json.loads(r["detail"])
    r["week_start"] = r["week_start"].isoformat() if isinstance(r["week_start"], date) else r["week_start"]
    return r


def save_files(conn, report_id: int, files: dict[str, tuple[str, str, bytes, str]]) -> None:
    with conn.cursor() as cur:
        for fmt, (filename, mime, content, digest) in files.items():
            cur.execute("""INSERT INTO weekly_report_files (report_id, format, filename, content_type, content, sha256, size_bytes) VALUES (%s, %s, %s, %s, %s, %s, %s)
                           ON CONFLICT (report_id, format) DO UPDATE SET filename = EXCLUDED.filename, content_type = EXCLUDED.content_type, content = EXCLUDED.content,
                           sha256 = EXCLUDED.sha256, size_bytes = EXCLUDED.size_bytes, created_at = now()""", (report_id, fmt, filename, mime, content, digest, len(content)))
    conn.commit()


def stored_formats(conn, report_id: int) -> set[str]:
    with conn.cursor() as cur:
        cur.execute("SELECT format FROM weekly_report_files WHERE report_id = %s", (report_id,))
        return {r[0] for r in cur.fetchall()}


def stored_files(conn, report_id: int) -> dict[str, tuple[str, bytes, str]]:
    with conn.cursor() as cur:
        cur.execute("SELECT format, filename, content, sha256 FROM weekly_report_files WHERE report_id = %s", (report_id,))
        return {f: (name, bytes(content), digest) for f, name, content, digest in cur.fetchall()}


# ---- demandes de relance ------------------------------------------------------------------------------------------------------------------------
def next_pending_request(conn) -> dict[str, Any] | None:
    """Prend la plus ancienne demande en attente et la passe à RUNNING dans la même transaction (SKIP LOCKED : jamais deux fois la même)."""
    with conn.cursor() as cur:
        cur.execute("""SELECT id, week_start, requested_by FROM weekly_report_requests WHERE status = 'PENDING' ORDER BY id LIMIT 1 FOR UPDATE SKIP LOCKED""")
        rows = _rows(cur)
        if not rows:
            conn.rollback()
            return None
        cur.execute("UPDATE weekly_report_requests SET status = 'RUNNING', updated_at = now(), lease_until = now() + interval '3 minutes' WHERE id = %s", (rows[0]["id"],))
    conn.commit()
    return rows[0]


def running_requests(conn) -> list[dict[str, Any]]:
    """Demandes RUNNING dont le bail est échu (ou absent) : candidates à la reprise."""
    with conn.cursor() as cur:
        cur.execute("""SELECT id, week_start, requested_by, lease_until FROM weekly_report_requests WHERE status = 'RUNNING' AND (lease_until IS NULL OR lease_until < now()) ORDER BY id FOR UPDATE SKIP LOCKED""")
        rows = _rows(cur)
    conn.rollback()
    return rows


def requeue_request(conn, request_id: int) -> None:
    with conn.cursor() as cur:
        cur.execute("UPDATE weekly_report_requests SET status = 'PENDING', lease_until = NULL, updated_at = now() WHERE id = %s AND status = 'RUNNING'", (request_id,))
    conn.commit()


def extend_lease(conn, request_id: int, dag_run_id: str) -> None:
    with conn.cursor() as cur:
        cur.execute("UPDATE weekly_report_requests SET lease_until = now() + interval '3 minutes', dag_run_id = %s, updated_at = now() WHERE id = %s AND status = 'RUNNING'", (dag_run_id, request_id))
    conn.commit()


def current_report_id(conn, week_start) -> int | None:
    with conn.cursor() as cur:
        cur.execute("SELECT id FROM weekly_revenue_reports WHERE week_start = %s AND status = 'CURRENT'", (week_start,))
        row = cur.fetchone()
        return row[0] if row else None


# ---- publication Delta, cible par cible ---------------------------------------------------------------------------------------------------------
def publication_states(conn, report_id: int) -> dict[str, str]:
    with conn.cursor() as cur:
        cur.execute("SELECT target, status FROM weekly_report_publications WHERE report_id = %s", (report_id,))
        return {t: s for t, s in cur.fetchall()}


def mark_publication(conn, report_id: int, target: str, status: str, detail: str | None = None) -> None:
    with conn.cursor() as cur:
        cur.execute("""INSERT INTO weekly_report_publications (report_id, target, status, attempts, detail) VALUES (%s, %s, %s, 1, %s)
                       ON CONFLICT (report_id, target) DO UPDATE SET status = EXCLUDED.status, attempts = weekly_report_publications.attempts + 1, detail = EXCLUDED.detail, updated_at = now()""",
                    (report_id, target, status, detail))
    conn.commit()


# ---- e-mails : état « envoi en cours » -------------------------------------------------------------------------------------------------------------
def notification_row(conn, report_id: int, recipient: str) -> dict[str, Any] | None:
    with conn.cursor() as cur:
        cur.execute("SELECT status, message_id, attempts, lease_until FROM weekly_report_notifications WHERE report_id = %s AND recipient = %s", (report_id, recipient))
        rows = _rows(cur)
    return rows[0] if rows else None


def begin_notification(conn, report_id: int, recipient: str, kind: str, message_id: str) -> None:
    """Écrit « SENDING » (bail de 3 minutes) AVANT l'envoi SMTP : un arrêt entre l'envoi et son enregistrement laisse une trace, l'issue est alors « inconnue » et non « jamais envoyé »."""
    with conn.cursor() as cur:
        cur.execute("""INSERT INTO weekly_report_notifications (report_id, recipient, kind, status, message_id, attempts, lease_until) VALUES (%s, %s, %s, 'SENDING', %s, 1, now() + interval '3 minutes')
                       ON CONFLICT (report_id, recipient) DO UPDATE SET status = 'SENDING', kind = EXCLUDED.kind, message_id = EXCLUDED.message_id,
                       attempts = weekly_report_notifications.attempts + 1, lease_until = now() + interval '3 minutes'
                       WHERE weekly_report_notifications.status <> 'SENT'""", (report_id, recipient, kind, message_id))
    conn.commit()


def finish_request(conn, request_id: int, *, status: str, outcome: str, report_id: int | None = None, dag_run_id: str | None = None) -> None:
    with conn.cursor() as cur:
        cur.execute("UPDATE weekly_report_requests SET status = %s, outcome = %s, report_id = %s, dag_run_id = coalesce(%s, dag_run_id), updated_at = now() WHERE id = %s",
                    (status, outcome[:500], report_id, dag_run_id, request_id))
    conn.commit()


# ---- notifications ------------------------------------------------------------------------------------------------------------------------------
def notification_status(conn, report_id: int, recipient: str) -> str | None:
    with conn.cursor() as cur:
        cur.execute("SELECT status FROM weekly_report_notifications WHERE report_id = %s AND recipient = %s", (report_id, recipient))
        row = cur.fetchone()
        return row[0] if row else None


def record_notification(conn, report_id: int, recipient: str, kind: str, status: str, detail: str | None = None) -> None:
    """Enregistre le résultat pour (révision, destinataire). Une notification ENVOYÉE n'est jamais réécrite : aucun doublon d'e-mail, même si la tâche est relancée.
    Un échec ou une absence de configuration peut être remplacé par un nouvel essai."""
    with conn.cursor() as cur:
        cur.execute("""INSERT INTO weekly_report_notifications (report_id, recipient, kind, status, detail, sent_at) VALUES (%s, %s, %s, %s, %s, CASE WHEN %s = 'SENT' THEN now() END)
                       ON CONFLICT (report_id, recipient) DO UPDATE SET status = EXCLUDED.status, detail = EXCLUDED.detail, sent_at = EXCLUDED.sent_at, lease_until = NULL
                       WHERE weekly_report_notifications.status <> 'SENT'""", (report_id, recipient, kind, status, detail, status))
    conn.commit()

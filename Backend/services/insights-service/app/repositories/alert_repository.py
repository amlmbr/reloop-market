"""Accès SQL au centre d'alertes (ADR-033) : incidents, historique, abonnements, file des notifications. Utilise le pool d'ÉCRITURE du service (rôle insights_svc : UPDATE sur les incidents,
INSERT sur l'historique, les abonnements et la file ; jamais d'écriture sur `alerts`, qui reste celle du moteur de la règle)."""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime
from typing import Any, Iterator

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

INCIDENT_COLS = ("id, alert_key, alert_type, severity, subject, message, engine, event_time, opened_at, last_occurrence_at, occurrences, resolved_at, handling_state, assignee, team, deferred_until, "
                 "dismissed_at, dismissed_by, dismissed_reason, dismissed_while_active, reminders_sent, last_reminder_at, version")


class AlertRepository:
    def __init__(self, pool: ConnectionPool):
        self.pool = pool

    def _rows(self, sql: str, params: Any = ()) -> list[dict[str, Any]]:
        with self.pool.connection() as c, c.cursor(row_factory=dict_row) as cur:
            cur.execute(sql, params)
            return cur.fetchall()

    @contextmanager
    def tx(self) -> Iterator[Any]:
        """Une transaction : tout ou rien (état, historique, file de notifications)."""
        with self.pool.connection() as c:
            with c.transaction():
                yield c

    @staticmethod
    def _one(c, sql: str, params: Any = ()) -> dict[str, Any] | None:
        with c.cursor(row_factory=dict_row) as cur:
            cur.execute(sql, params)
            return cur.fetchone()

    # ---- lecture -------------------------------------------------------------------------------------------------------------------------------
    @staticmethod
    def _where(types: list[str], state: str | None, handling: str | None, alert_type: str | None, severity: str | None, q: str | None) -> tuple[str, list[Any]]:
        where, p = ["alert_type = ANY(%s)"], [types]
        if state == "open":
            where.append("resolved_at IS NULL")
        elif state == "resolved":
            where.append("resolved_at IS NOT NULL")
        if handling:
            if handling == "UNACKNOWLEDGED":     # un report échu compte comme non acquitté (voir alert_rules.effective_handling)
                where.append("(handling_state = 'UNACKNOWLEDGED' OR (handling_state = 'DEFERRED' AND deferred_until <= now()))")
            elif handling == "DEFERRED":
                where.append("handling_state = 'DEFERRED' AND deferred_until > now()")
            else:
                where.append("handling_state = %s"); p.append(handling)
        if alert_type:
            where.append("alert_type = %s"); p.append(alert_type)
        if severity:
            where.append("severity = %s"); p.append(severity)
        if q:
            where.append("(alert_key ILIKE %s OR coalesce(subject, '') ILIKE %s OR message ILIKE %s OR coalesce(assignee, '') ILIKE %s OR id::text = %s)")
            like = f"%{q.strip()}%"
            p += [like, like, like, like, q.strip().removeprefix("ALERT-")]
        return " AND ".join(where), p

    def page(self, types: list[str], state: str | None, handling: str | None, alert_type: str | None, severity: str | None, q: str | None, page: int, size: int) -> tuple[list[dict], int]:
        where, p = self._where(types, state, handling, alert_type, severity, q)
        rows = self._rows(f"SELECT {INCIDENT_COLS} FROM alert_incidents WHERE {where} ORDER BY (resolved_at IS NULL) DESC, severity_rank(severity) DESC, opened_at DESC, id DESC LIMIT %s OFFSET %s",
                          [*p, size, (page - 1) * size])
        total = self._rows(f"SELECT count(*) AS n FROM alert_incidents WHERE {where}", p)[0]["n"]
        return rows, total

    def counters(self, types: list[str]) -> dict[str, int]:
        r = self._rows("""SELECT count(*) FILTER (WHERE resolved_at IS NULL) AS open,
                                 count(*) FILTER (WHERE resolved_at IS NULL AND (handling_state = 'UNACKNOWLEDGED' OR (handling_state = 'DEFERRED' AND deferred_until <= now()))) AS unacknowledged,
                                 count(*) FILTER (WHERE resolved_at IS NULL AND handling_state = 'ACKNOWLEDGED') AS acknowledged,
                                 count(*) FILTER (WHERE resolved_at IS NULL AND handling_state = 'ASSIGNED') AS assigned,
                                 count(*) FILTER (WHERE resolved_at IS NULL AND handling_state = 'DEFERRED' AND deferred_until > now()) AS deferred,
                                 count(*) FILTER (WHERE resolved_at IS NOT NULL) AS resolved,
                                 count(*) FILTER (WHERE resolved_at IS NULL AND dismissed_while_active) AS dismissed_while_active,
                                 count(*) FILTER (WHERE resolved_at IS NULL AND severity = 'CRITICAL') AS critical
                          FROM alert_incidents WHERE alert_type = ANY(%s)""", (types,))[0]
        return {k: int(v) for k, v in r.items()}

    def find(self, incident_id: int) -> dict | None:
        rows = self._rows(f"SELECT {INCIDENT_COLS} FROM alert_incidents WHERE id = %s", (incident_id,))
        return rows[0] if rows else None

    def events(self, incident_id: int) -> list[dict]:
        return self._rows("SELECT id, kind, actor, actor_role, comment, detail, occurred_at FROM alert_events WHERE incident_id = %s ORDER BY occurred_at, id", (incident_id,))

    def notifications(self, incident_id: int) -> list[dict]:
        return self._rows("""SELECT n.id, n.transition, n.channel, n.recipient, n.status, n.attempts, n.last_error, n.transport, n.created_at, n.sent_at, s.team
                             FROM notification_outbox n JOIN alert_subscriptions s ON s.id = n.subscription_id WHERE n.incident_id = %s ORDER BY n.created_at, n.id""", (incident_id,))

    # ---- actions (dans une transaction) -----------------------------------------------------------------------------------------------------
    def lock(self, c, incident_id: int) -> dict | None:
        return self._one(c, f"SELECT {INCIDENT_COLS} FROM alert_incidents WHERE id = %s FOR UPDATE", (incident_id,))

    @staticmethod
    def event(c, incident_id: int, kind: str, actor: str, role: str, comment: str | None = None, detail: dict | None = None) -> None:
        c.execute("INSERT INTO alert_events (incident_id, kind, actor, actor_role, comment, detail) VALUES (%s, %s, %s, %s, %s, %s)", (incident_id, kind, actor, role, comment, Jsonb(detail or {})))

    @staticmethod
    def comment_key_used(c, incident_id: int, actor: str, key: str) -> bool:
        return c.execute("SELECT 1 FROM alert_events WHERE incident_id = %s AND kind = 'COMMENTED' AND actor = %s AND detail->>'idempotency_key' = %s", (incident_id, actor, key)).fetchone() is not None

    @staticmethod
    def set_handling(c, incident_id: int, state: str, assignee: str | None = None, team: str | None = None, deferred_until: datetime | None = None) -> None:
        c.execute("UPDATE alert_incidents SET handling_state = %s, assignee = %s, team = %s, deferred_until = %s, version = version + 1 WHERE id = %s",
                  (state, assignee, team, deferred_until, incident_id))

    @staticmethod
    def dismiss(c, incident_id: int, actor: str, reason: str, while_active: bool) -> None:
        c.execute("UPDATE alert_incidents SET dismissed_at = now(), dismissed_by = %s, dismissed_reason = %s, dismissed_while_active = %s, version = version + 1 WHERE id = %s",
                  (actor, reason, while_active, incident_id))

    # ---- abonnements -------------------------------------------------------------------------------------------------------------------------
    def subscriptions(self) -> list[dict]:
        return self._rows("SELECT id, team, email, alert_types, min_severity, notify_resolution, remind_after_min, active, is_synthetic, created_by, created_at FROM alert_subscriptions ORDER BY team, email")

    def add_subscription(self, c, team: str, email: str, alert_types: list[str] | None, min_severity: str, notify_resolution: bool, remind_after_min: int | None, actor: str) -> dict | None:
        return self._one(c, """INSERT INTO alert_subscriptions (team, email, alert_types, min_severity, notify_resolution, remind_after_min, created_by)
                               VALUES (%s, %s, %s, %s, %s, %s, %s) ON CONFLICT (team, email) DO NOTHING
                               RETURNING id, team, email, alert_types, min_severity, notify_resolution, remind_after_min, active, is_synthetic, created_by, created_at""",
                         (team, email, alert_types, min_severity, notify_resolution, remind_after_min, actor))

    def set_subscription_active(self, c, sub_id: int, active: bool) -> dict | None:
        return self._one(c, """UPDATE alert_subscriptions SET active = %s WHERE id = %s
                               RETURNING id, team, email, alert_types, min_severity, notify_resolution, remind_after_min, active, is_synthetic, created_by, created_at""", (active, sub_id))

    # ---- worker : file des notifications ------------------------------------------------------------------------------------------------------
    def reopen_deferred(self) -> list[int]:
        """Un report échu redonne l'incident à l'équipe (non acquitté) ; l'historique garde la trace."""
        with self.tx() as c:
            rows = c.execute("""UPDATE alert_incidents SET handling_state = 'UNACKNOWLEDGED', deferred_until = NULL, version = version + 1
                                WHERE resolved_at IS NULL AND handling_state = 'DEFERRED' AND deferred_until <= now() RETURNING id""").fetchall()
            for (i,) in rows:
                self.event(c, i, "DEFERRED", "moteur", "system", None, {"ended": True})
            return [r[0] for r in rows]

    def enqueue_reminders(self, max_reminders: int) -> int:
        """Rappels BORNÉS : un incident encore ouvert, non acquitté, ni différé ni écarté, rappelle chaque abonné concerné après son délai, `max_reminders` fois au plus."""
        with self.tx() as c:
            due = c.execute("""SELECT i.id, i.reminders_sent FROM alert_incidents i
                               WHERE i.resolved_at IS NULL AND i.dismissed_at IS NULL AND i.handling_state = 'UNACKNOWLEDGED' AND i.reminders_sent < %s
                               FOR UPDATE SKIP LOCKED""", (max_reminders,)).fetchall()
            sent = 0
            for incident_id, done in due:
                n = c.execute("""INSERT INTO notification_outbox (notification_key, incident_id, subscription_id, transition, recipient)
                                 SELECT 'incident:' || i.id || ':REMINDER:' || (%s + 1) || ':' || s.id, i.id, s.id, 'REMINDER', s.email
                                 FROM alert_incidents i JOIN alert_subscriptions s ON s.active AND s.remind_after_min IS NOT NULL
                                 WHERE i.id = %s AND (s.alert_types IS NULL OR i.alert_type = ANY (s.alert_types)) AND severity_rank(i.severity) >= severity_rank(s.min_severity)
                                   AND now() >= coalesce(i.last_reminder_at, i.opened_at) + s.remind_after_min * interval '1 minute'
                                 ON CONFLICT (notification_key) DO NOTHING""", (done, incident_id)).rowcount
                if n:
                    c.execute("UPDATE alert_incidents SET reminders_sent = reminders_sent + 1, last_reminder_at = now(), version = version + 1 WHERE id = %s", (incident_id,))
                    self.event(c, incident_id, "REMINDER", "moteur", "system", None, {"rank": done + 1, "recipients": n})
                    sent += n
            return sent

    def claim_due(self, limit: int) -> list[dict]:
        """Prend les notifications à émettre (SKIP LOCKED : plusieurs workers ne s'écrasent pas) et les marque SENDING avec une tentative de plus."""
        with self.tx() as c:
            c.execute("""UPDATE notification_outbox SET status = 'UNCERTAIN', last_error = 'envoi interrompu : acceptation par le serveur SMTP incertaine', next_attempt_at = now()
                         WHERE status = 'SENDING' AND sending_since < now() - interval '5 minutes'""")
            with c.cursor(row_factory=dict_row) as cur:
                cur.execute("""SELECT n.id, n.notification_key, n.incident_id, n.transition, n.recipient, n.attempts, n.status AS previous_status, s.team, s.is_synthetic
                               FROM notification_outbox n JOIN alert_subscriptions s ON s.id = n.subscription_id
                               WHERE n.status IN ('PENDING', 'UNCERTAIN') AND n.next_attempt_at <= now()
                               ORDER BY n.next_attempt_at, n.id LIMIT %s FOR UPDATE OF n SKIP LOCKED""", (limit,))
                rows = cur.fetchall()
            for r in rows:
                c.execute("UPDATE notification_outbox SET status = 'SENDING', attempts = attempts + 1, sending_since = now() WHERE id = %s", (r["id"],))
                r["attempts"] += 1
            return rows

    def mark(self, notification_id: int, status: str, error: str | None = None, transport: str | None = None, retry_in_seconds: float | None = None) -> None:
        with self.tx() as c:
            c.execute("""UPDATE notification_outbox SET status = %s, last_error = %s, transport = coalesce(%s, transport), sending_since = NULL,
                                sent_at = CASE WHEN %s = 'SENT' THEN now() ELSE sent_at END,
                                next_attempt_at = CASE WHEN %s::float8 IS NOT NULL THEN now() + %s::float8 * interval '1 second' ELSE next_attempt_at END
                         WHERE id = %s""", (status, error, transport, status, retry_in_seconds, retry_in_seconds, notification_id))

    def queue_stats(self) -> dict:
        """Profondeur de la file par état et âge (secondes) du plus ancien message encore à envoyer : lecture seule, pour la supervision."""
        depth = {r["status"]: r["n"] for r in self._rows("SELECT status, count(*) AS n FROM notification_outbox GROUP BY status")}
        oldest = self._rows("SELECT extract(epoch FROM now() - min(created_at)) AS age FROM notification_outbox WHERE status IN ('PENDING', 'SENDING', 'UNCERTAIN')")[0]["age"]
        return {"depth": depth, "oldest_pending_seconds": float(oldest) if oldest is not None else None}

    def release(self, notification_id: int, previous_status: str) -> None:
        """Rend une notification prise mais NON essayée (le transport est tombé pendant le tour) : même statut qu'avant, la tentative n'est pas comptée."""
        with self.tx() as c:
            c.execute("UPDATE notification_outbox SET status = %s, attempts = greatest(attempts - 1, 0), sending_since = NULL WHERE id = %s AND status = 'SENDING'", (previous_status, notification_id))

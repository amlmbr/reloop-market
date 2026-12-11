"""Worker d'envoi des notifications d'alerte (ADR-033) : vide la file `notification_outbox`, SANS jamais ralentir ni arrêter le moteur qui écrit les alertes (Spark, Flink) :
la file est écrite dans la transaction du moteur, ce processus est séparé. Il applique : report échu -> non acquitté, rappels bornés, envoi par le transport configuré, tentatives bornées avec
attente croissante, états explicites (SENT, FAILED, UNCERTAIN, SKIPPED) et risque de doublon signalé quand l'acceptation par le serveur SMTP est incertaine.

Lancement : `python -m app.worker` (service Compose `notification-worker`). Transport `capture` (défaut) : Mailpit, aucun message ne quitte la plateforme. Transport `smtp` : réel, refusé
tant que le serveur n'est pas configuré ; les adresses de démonstration n'y sont jamais envoyées."""
from __future__ import annotations

import logging
import signal
import time

from psycopg_pool import ConnectionPool

from . import worker_metrics
from .core.config import Settings, get_settings
from .core.logging_config import configure_logging
from .repositories.alert_repository import AlertRepository
from .services.notifications import NOT_SENT, REFUSED, UNCERTAIN, SmtpTransport, backoff_seconds, build_message, classify, render

log = logging.getLogger("reloop.notifications")


def build_transport(s: Settings) -> SmtpTransport | None:
    """None si le transport demandé n'est pas utilisable (réel sans serveur configuré) : le worker n'envoie alors RIEN et le dit."""
    if s.notify_transport == "capture":
        return SmtpTransport(s.smtp_host, s.smtp_port, timeout=s.smtp_timeout_seconds, name="capture")
    if s.notify_transport == "smtp":
        if not s.smtp_host or s.smtp_host == "mailpit":
            return None
        return SmtpTransport(s.smtp_host, s.smtp_port, s.smtp_user, s.smtp_password, s.smtp_starttls, s.smtp_timeout_seconds, name="smtp")
    return None


def deliver(repo: AlertRepository, transport: SmtpTransport, s: Settings, n: dict) -> str:
    """Envoie UNE notification et enregistre le résultat ; retourne le statut écrit."""
    if transport.name == "smtp" and n["is_synthetic"]:
        repo.mark(n["id"], "SKIPPED", "adresse de démonstration : jamais envoyée par un transport réel")
        return "SKIPPED"
    incident = repo.find(n["incident_id"])
    if incident is None:
        repo.mark(n["id"], "FAILED", "incident introuvable")
        return "FAILED"
    subject, text, body = render(incident, n["transition"], n["team"], s.public_url)
    message = build_message(subject, text, body, s.smtp_from, n["recipient"], n["notification_key"], possible_duplicate=n["previous_status"] == "UNCERTAIN")
    try:
        transport.send(message)
    except Exception as e:  # noqa: BLE001 : tout échec d'envoi est classé, jamais propagé au moteur ni perdu
        kind = classify(e)
        error = f"{type(e).__name__}: {e}"[:300]
        if kind == REFUSED:
            repo.mark(n["id"], "FAILED", error, transport.name)
            return "FAILED"
        if n["attempts"] >= s.max_attempts:
            repo.mark(n["id"], "FAILED", f"{error} (abandon après {n['attempts']} tentatives" + ("; acceptation incertaine : doublon possible)" if kind == UNCERTAIN else ")"), transport.name)
            return "FAILED"
        status = "UNCERTAIN" if kind == UNCERTAIN else "PENDING"
        repo.mark(n["id"], status, error, transport.name, retry_in_seconds=backoff_seconds(n["attempts"]))
        return status
    repo.mark(n["id"], "SENT", None, transport.name)
    return "SENT"


def run_once(repo: AlertRepository, transport: SmtpTransport | None, s: Settings, batch: int = 20) -> dict[str, int]:
    """Un tour : reports échus, rappels, puis envoi des notifications dues. Un tour qui échoue ne fait rien perdre : tout est dans la base."""
    out = {"reopened": len(repo.reopen_deferred()), "reminders": repo.enqueue_reminders(s.reminders_max), "sent": 0, "retry": 0, "failed": 0, "skipped": 0}
    if transport is None:
        return out
    transport_down = False
    for n in repo.claim_due(batch):
        if transport_down:                       # disjoncteur : le serveur SMTP vient de tomber, inutile d'attendre le délai de chacune des suivantes
            repo.release(n["id"], n["previous_status"])
            continue
        status = deliver(repo, transport, s, n)
        out["sent" if status == "SENT" else "failed" if status == "FAILED" else "skipped" if status == "SKIPPED" else "retry"] += 1
        transport_down = status in ("PENDING", "UNCERTAIN")
    return out


def main() -> int:
    configure_logging()
    s = get_settings()
    transport = build_transport(s)
    if transport is None:
        log.error("transport « %s » non configuré : aucune notification ne sera envoyée (NOT_CONFIGURED). Les notifications restent en file.", s.notify_transport,
                  extra={"event": "notify_not_configured"})
    else:
        log.info("transport %s -> %s:%s", transport.name, transport.host, transport.port, extra={"event": "notify_start"})
    worker_metrics.start(s.metrics_port, s.notify_transport, transport is not None)
    pool = ConnectionPool(f"host={s.pg_host} port={s.pg_port} dbname={s.pg_db} user={s.pg_user} password={s.pg_password} connect_timeout=3", min_size=1, max_size=2, open=True)
    repo = AlertRepository(pool)
    stop = {"now": False}
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: stop.update(now=True))
    while not stop["now"]:
        try:
            r = run_once(repo, transport, s)
            worker_metrics.observe_tick(r, repo.queue_stats())
            if any(r.values()):
                log.info("tour : %s", r, extra={"event": "notify_tick", **r})
        except Exception as e:  # noqa: BLE001 : le worker ne s'arrête jamais sur une panne de base ou de réseau
            worker_metrics.observe_failure()
            log.warning("tour impossible : %s", e, extra={"event": "notify_tick_failed"})
        time.sleep(s.worker_interval_seconds)
    pool.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

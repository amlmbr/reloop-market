"""Mesures Prometheus du worker de notifications (ADR-037) : ce que la supervision TECHNIQUE doit voir, sans jamais mélanger avec les alertes MÉTIER (celles-ci vivent dans le centre d'alertes).

  * profondeur de la file par état et âge du plus ancien message en attente : une file qui vieillit est le symptôme d'un worker arrêté ou d'un serveur SMTP en panne ;
  * compteurs d'envoi par issue (envoyé, à retenter, échec définitif, ignoré) ;
  * horodatage du dernier tour RÉUSSI et nombre de tours en échec : un worker vivant mais incapable de lire la base se voit ici (pas seulement par un port fermé).
Aucune adresse ni aucun contenu de message n'est jamais exposé : uniquement des nombres.
"""
from __future__ import annotations

import time

from prometheus_client import Counter, Gauge, start_http_server

QUEUE_STATES = ("PENDING", "SENDING", "SENT", "FAILED", "UNCERTAIN", "SKIPPED")

QUEUE_DEPTH = Gauge("reloop_notification_queue_depth", "Notifications dans la file, par état", ["status"])
OLDEST_PENDING = Gauge("reloop_notification_oldest_pending_age_seconds", "Âge du plus ancien message encore à envoyer (en attente, en cours ou incertain) ; 0 si la file est vide")
NOTIFICATIONS = Counter("reloop_notifications_total", "Issues d'envoi traitées par ce worker", ["outcome"])
LAST_TICK = Gauge("reloop_notification_worker_last_successful_tick_timestamp_seconds", "Horodatage Unix du dernier tour terminé sans erreur")
TICK_FAILURES = Counter("reloop_notification_worker_tick_failures_total", "Tours interrompus par une erreur (base ou réseau injoignable)")
TRANSPORT = Gauge("reloop_notification_transport_configured", "1 si un transport d'envoi est configuré, 0 sinon (NOT_CONFIGURED)", ["transport"])

_OUTCOME = {"sent": "sent", "retry": "retry", "failed": "failed", "skipped": "skipped"}


def start(port: int, transport_name: str, configured: bool) -> None:
    start_http_server(port)
    TRANSPORT.labels(transport=transport_name).set(1 if configured else 0)
    for state in QUEUE_STATES:
        QUEUE_DEPTH.labels(status=state).set(0)
    for outcome in _OUTCOME.values():           # un compteur créé à 0 : son premier échec est visible par increase() (sinon la série naîtrait à 1)
        NOTIFICATIONS.labels(outcome=outcome).inc(0)


def observe_tick(result: dict[str, int], stats: dict, now: float | None = None) -> None:
    """Met à jour les mesures après un tour réussi. `stats` : {"depth": {état: n}, "oldest_pending_seconds": float | None}."""
    for key, outcome in _OUTCOME.items():
        if result.get(key):
            NOTIFICATIONS.labels(outcome=outcome).inc(result[key])
    for state in QUEUE_STATES:
        QUEUE_DEPTH.labels(status=state).set(stats["depth"].get(state, 0))
    OLDEST_PENDING.set(stats["oldest_pending_seconds"] or 0)
    LAST_TICK.set(now if now is not None else time.time())


def observe_failure() -> None:
    TICK_FAILURES.inc()

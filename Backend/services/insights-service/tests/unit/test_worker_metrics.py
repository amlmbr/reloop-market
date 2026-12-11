"""Mesures du worker de notifications : file, âge du plus ancien message, issues d'envoi, dernier tour réussi ; aucun contenu ni adresse n'est exposé."""
from prometheus_client import REGISTRY

from app import worker_metrics as M


def value(name, labels=None):
    return REGISTRY.get_sample_value(name, labels or {})


def test_a_successful_tick_publishes_the_queue_and_the_outcomes():
    before = value("reloop_notifications_total", {"outcome": "sent"}) or 0
    M.observe_tick({"sent": 3, "retry": 1, "failed": 0, "skipped": 2}, {"depth": {"PENDING": 4, "SENT": 10, "FAILED": 1}, "oldest_pending_seconds": 42.5}, now=1_700_000_000.0)
    assert value("reloop_notifications_total", {"outcome": "sent"}) == before + 3
    assert value("reloop_notification_queue_depth", {"status": "PENDING"}) == 4
    assert value("reloop_notification_queue_depth", {"status": "UNCERTAIN"}) == 0, "un état absent est publié à zéro, jamais omis"
    assert value("reloop_notification_oldest_pending_age_seconds") == 42.5
    assert value("reloop_notification_worker_last_successful_tick_timestamp_seconds") == 1_700_000_000.0


def test_an_empty_queue_has_no_age_and_a_failed_tick_is_counted_without_touching_the_last_success():
    M.observe_tick({}, {"depth": {}, "oldest_pending_seconds": None}, now=1_700_000_100.0)
    assert value("reloop_notification_oldest_pending_age_seconds") == 0
    failures = value("reloop_notification_worker_tick_failures_total") or 0
    M.observe_failure()
    assert value("reloop_notification_worker_tick_failures_total") == failures + 1
    assert value("reloop_notification_worker_last_successful_tick_timestamp_seconds") == 1_700_000_100.0


def test_only_numbers_are_exposed():
    names = {m.name for m in REGISTRY.collect() if m.name.startswith("reloop_notification")}
    assert "reloop_notification_queue_depth" in names and "reloop_notification_oldest_pending_age_seconds" in names
    assert not any("recipient" in n or "email" in n or "subject" in n for n in names)

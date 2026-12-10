"""Worker de notification : tentatives bornées, états explicites, doublon possible signalé, transport réel jamais utilisé pour une adresse de démonstration. Dépôt et transport simulés."""
import smtplib
from datetime import datetime, timezone

from app.core.config import Settings
from app.services.notifications import SmtpTransport
from app.worker import build_transport, deliver, run_once

INCIDENT = {"id": 1, "alert_type": "LOW_STOCK", "severity": "CRITICAL", "subject": "1/1", "message": "m", "event_time": datetime(2026, 12, 10, 10, 0, tzinfo=timezone.utc), "team": None}


class FakeRepo:
    def __init__(self):
        self.marks, self.due = [], []

    def find(self, i):
        return INCIDENT

    def mark(self, nid, status, error=None, transport=None, retry_in_seconds=None):
        self.marks.append((nid, status, error, retry_in_seconds))

    def reopen_deferred(self):
        return []

    def enqueue_reminders(self, m):
        return 0

    def claim_due(self, n):
        return self.due

    def release(self, nid, previous):
        self.marks.append((nid, "RELEASED", previous, None))


class Transport(SmtpTransport):
    def __init__(self, error=None, name="capture"):
        super().__init__("h", 1, name=name)
        self.error, self.sent = error, []

    def send(self, message):
        if self.error:
            raise self.error
        self.sent.append(message)


def note(**kw):
    return {"id": 1, "notification_key": "k", "incident_id": 1, "transition": "OPENED", "recipient": "a@reloop.example", "attempts": 1, "previous_status": "PENDING", "team": "logistics",
            "is_synthetic": True, **kw}


S = Settings(max_attempts=3)


def test_a_sent_message_is_marked_sent():
    r, t = FakeRepo(), Transport()
    assert deliver(r, t, S, note()) == "SENT" and r.marks == [(1, "SENT", None, None)] and len(t.sent) == 1


def test_a_smtp_outage_keeps_the_notification_pending_with_a_growing_delay_then_gives_up():
    r = FakeRepo()
    t = Transport(ConnectionRefusedError("down"))
    assert deliver(r, t, S, note(attempts=1)) == "PENDING" and r.marks[-1][3] == 30.0
    assert deliver(r, t, S, note(attempts=2)) == "PENDING" and r.marks[-1][3] == 60.0
    assert deliver(r, t, S, note(attempts=3)) == "FAILED" and "abandon après 3 tentatives" in r.marks[-1][2]


def test_an_uncertain_acceptance_is_kept_explicit_and_the_retry_is_flagged_as_a_possible_duplicate():
    r = FakeRepo()
    assert deliver(r, Transport(smtplib.SMTPServerDisconnected("cut")), S, note()) == "UNCERTAIN"
    t = Transport()
    assert deliver(r, t, S, note(previous_status="UNCERTAIN")) == "SENT" and t.sent[0]["X-ReLoop-Possible-Duplicate"] == "true"


def test_a_refused_recipient_is_not_retried():
    r = FakeRepo()
    assert deliver(r, Transport(smtplib.SMTPRecipientsRefused({"a@b.c": (550, b"no")})), S, note()) == "FAILED" and r.marks[-1][3] is None


def test_the_real_transport_never_sends_to_a_demonstration_address():
    r, t = FakeRepo(), Transport(name="smtp")
    assert deliver(r, t, S, note(is_synthetic=True)) == "SKIPPED" and not t.sent
    assert deliver(r, t, S, note(is_synthetic=False)) == "SENT" and len(t.sent) == 1


def test_the_real_transport_is_not_configured_without_a_real_server_and_then_nothing_is_sent():
    assert build_transport(Settings(notify_transport="smtp", smtp_host="mailpit")) is None
    assert build_transport(Settings(notify_transport="smtp", smtp_host="")) is None
    assert build_transport(Settings(notify_transport="smtp", smtp_host="smtp.exemple.test")).name == "smtp"
    assert build_transport(Settings(notify_transport="capture")).name == "capture"
    assert build_transport(Settings(notify_transport="autre")) is None
    r = FakeRepo(); r.due = [note()]
    assert run_once(r, None, S) == {"reopened": 0, "reminders": 0, "sent": 0, "retry": 0, "failed": 0, "skipped": 0} and r.marks == []


def test_a_tick_counts_what_it_did():
    r = FakeRepo(); r.due = [note(id=1), note(id=2)]
    out = run_once(r, Transport(), S)
    assert out["sent"] == 2 and out["failed"] == 0


def test_when_the_transport_falls_the_rest_of_the_tick_is_released_without_waiting_or_counting_an_attempt():
    r = FakeRepo(); r.due = [note(id=1), note(id=2), note(id=3)]
    out = run_once(r, Transport(ConnectionRefusedError("down")), S)
    assert out["retry"] == 1 and out["sent"] == 0
    assert [(m[0], m[1]) for m in r.marks] == [(1, "PENDING"), (2, "RELEASED"), (3, "RELEASED")], "une seule tentative réelle ; les autres sont rendues intactes"

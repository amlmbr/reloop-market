"""E-mails d'alerte : contenu utile et sûr, calendrier de reprise, classement des échecs d'envoi."""
import smtplib
import socket
from datetime import datetime, timezone

from app.services.notifications import NOT_SENT, REFUSED, UNCERTAIN, backoff_seconds, build_message, classify, link, reference, render

INCIDENT = {"id": 42, "alert_type": "LOW_STOCK", "severity": "CRITICAL", "subject": "12/3", "message": "Référence 12, entrepôt 3 : 0 unité(s) disponible(s) (seuil d'alerte 5).",
            "event_time": datetime(2026, 12, 10, 11, 30, tzinfo=timezone.utc), "team": None}


def test_an_opening_mail_carries_reference_type_severity_date_object_finding_action_team_and_a_login_link():
    subject, text, html = render(INCIDENT, "OPENED", "logistics", "http://localhost:8082/")
    assert subject == "[ReLoop] Nouvelle alerte · critique · Stock bas · ALERT-42"
    for part in ("ALERT-42", "Stock bas", "critique", "10/12/2026 12:30 (heure de Paris)", "12/3", "0 unité(s) disponible(s)", "réapprovisionnement", "logistics",
                 "http://localhost:8082/alerts?incident=42"):
        assert part in text, part
    assert "<a href='http://localhost:8082/alerts?incident=42'>" in html and "connexion requise" in html


def test_no_secret_token_or_personal_data_travels_in_the_message():
    _, text, html = render(INCIDENT, "OPENED", "logistics", "http://localhost:8082")
    for forbidden in ("eyJ", "Bearer", "token=", "access_token", "password"):
        assert forbidden not in text and forbidden not in html


def test_html_in_a_finding_is_escaped():
    evil = {**INCIDENT, "message": "<script>alert(1)</script>"}
    _, _, html = render(evil, "OPENED", "logistics", "http://x")
    assert "<script>" not in html and "&lt;script&gt;" in html


def test_resolution_and_reminder_have_their_own_subject_and_the_resolution_asks_for_no_action():
    s1, t1, _ = render(INCIDENT, "RESOLVED", "logistics", "http://x")
    s2, _, _ = render(INCIDENT, "REMINDER", "logistics", "http://x")
    assert "Alerte résolue" in s1 and "Aucune action" in t1 and "Rappel" in s2
    assert reference(7) == "ALERT-7" and link("http://x/", 7) == "http://x/alerts?incident=7"


def test_the_retry_schedule_doubles_and_is_capped():
    assert [backoff_seconds(n) for n in (1, 2, 3, 4, 5, 6, 7, 8)] == [30.0, 60.0, 120.0, 240.0, 480.0, 600.0, 600.0, 600.0]


def test_failures_are_classified_by_what_we_know_about_delivery():
    assert classify(ConnectionRefusedError()) == NOT_SENT and classify(socket.gaierror()) == NOT_SENT and classify(smtplib.SMTPConnectError(421, "x")) == NOT_SENT
    assert classify(smtplib.SMTPRecipientsRefused({"a@b.c": (550, b"no")})) == REFUSED and classify(smtplib.SMTPAuthenticationError(535, b"bad")) == REFUSED
    assert classify(smtplib.SMTPServerDisconnected()) == UNCERTAIN and classify(TimeoutError()) == UNCERTAIN


def test_a_possible_duplicate_is_flagged_in_the_header_and_the_key_is_carried():
    m = build_message("S", "t", "<p>h</p>", "a@reloop.example", "b@reloop.example", "incident:1:OPENED:0:1", possible_duplicate=True)
    assert m["X-ReLoop-Possible-Duplicate"] == "true" and m["X-ReLoop-Notification-Key"] == "incident:1:OPENED:0:1"
    assert build_message("S", "t", "<p>h</p>", "a@reloop.example", "b@reloop.example", "k")["X-ReLoop-Possible-Duplicate"] is None

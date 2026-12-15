"""Centre d'alertes et e-mails d'équipe (ADR-033), sur la pile réelle : PostgreSQL (déclencheur de cycle de vie), insights-service (API), worker et serveur de CAPTURE SMTP (Mailpit).
Le moteur de la règle (Spark aujourd'hui, Flink pour les règles qui lui sont attribuées) est joué par les MÊMES instructions SQL que le pipeline (`upsert_alert`, résolution) avec le rôle
d'écriture du pipeline : l'e-mail, l'incident et la file ne dépendent pas du moteur qui écrit. Aucun message ne quitte la plateforme : tout part vers Mailpit.
Prérequis : `docker compose --profile core --profile data up -d` (insights-service, mailpit, notification-worker)."""
import json
import subprocess
import time
import uuid
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from conftest import GATEWAY, kc, pg_connect, pg_superuser, services
from http_checks import TokenBook

auth = services.auth

INSIGHTS = "http://127.0.0.1:8005"
MAILPIT = "http://127.0.0.1:18025"
PREFIX = "LOW_STOCK:99______:"     # EXACTEMENT les produits à 8 chiffres (99 000 000 et plus) créés par ce module ; le motif plus large « LOW_STOCK:99 » supprimait aussi les alertes des produits 990500 à 990511 du générateur (Kafka les gardait : Flink divergeait)


@pytest.fixture(scope="module")
def tokens():
    pw = kc.seed_password()
    login = lambda client, user: (lambda: kc.login(client, user, pw).access_token)      # redemandé par TokenBook si le jeton est expiré
    return TokenBook({name: login(client, user) for name, client, user in (
        ("admin", "reloop-admin-web", "admin.demo"), ("logistics", "reloop-admin-web", "logistics.demo"), ("analyst", "reloop-admin-web", "analyst.demo"),
        ("sales", "reloop-admin-web", "sales.demo"), ("catalog_manager", "reloop-admin-web", "catalog.demo"), ("customer", "reloop-customer-web", "customer.a"),
        ("courier", "reloop-admin-web", "courier.a"))})


def purge():
    """Retire ce que les tests ont créé : alertes de test, leurs incidents, historiques, notifications et les abonnements de test."""
    with pg_superuser() as c:
        c.autocommit = True
        c.execute("DELETE FROM analytics.notification_outbox WHERE incident_id IN (SELECT id FROM analytics.alert_incidents WHERE alert_key LIKE %s OR alert_key LIKE 'PAYMENT_FAILURE:TST-%%')", (PREFIX + "%",))
        c.execute("DELETE FROM analytics.alert_events WHERE incident_id IN (SELECT id FROM analytics.alert_incidents WHERE alert_key LIKE %s OR alert_key LIKE 'PAYMENT_FAILURE:TST-%%')", (PREFIX + "%",))
        c.execute("DELETE FROM analytics.alert_incidents WHERE alert_key LIKE %s OR alert_key LIKE 'PAYMENT_FAILURE:TST-%%'", (PREFIX + "%",))
        c.execute("DELETE FROM analytics.alerts WHERE alert_key LIKE %s OR alert_key LIKE 'PAYMENT_FAILURE:TST-%%'", (PREFIX + "%",))
        c.execute("DELETE FROM analytics.alerts_shadow WHERE alert_key LIKE %s OR alert_key LIKE 'PAYMENT_FAILURE:TST-%%'", (PREFIX + "%",))      # et la trace des moteurs (V10)
        c.execute("DELETE FROM analytics.notification_outbox WHERE subscription_id IN (SELECT id FROM analytics.alert_subscriptions WHERE email LIKE 'tst-%%@reloop.example')")
        c.execute("DELETE FROM analytics.alert_subscriptions WHERE email LIKE 'tst-%%@reloop.example'")


@pytest.fixture(autouse=True)
def only_this_tests_subscribers():
    """Les abonnements créés par un test précédent ne reçoivent pas les alertes du test suivant (isolation) ; les abonnements de démonstration ne comptent pas dans les vérifications."""
    su("UPDATE analytics.alert_subscriptions SET active = FALSE WHERE email LIKE 'tst-%%@reloop.example'")


@pytest.fixture(scope="module", autouse=True)
def clean_around():
    purge()
    yield
    purge()


# ---- le moteur de la règle (mêmes instructions que Backend/data/streaming/pipeline.py) ------------------------------------------------------------------
def new_key(kind="LOW_STOCK"):
    n = 99_000_000 + uuid.uuid4().int % 900_000
    return (f"LOW_STOCK:{n}:3", f"{n}/3") if kind == "LOW_STOCK" else (f"PAYMENT_FAILURE:TST-{uuid.uuid4().hex[:8]}", None)


def engine_raise(key, kind="LOW_STOCK", severity="WARNING", subject=None, message=None):
    with pg_connect("analytics_writer") as c:
        c.execute("""INSERT INTO alerts (alert_key, alert_type, severity, subject, message, raised_at, last_seen_at, active) VALUES (%s, %s, %s, %s, %s, now(), now(), TRUE)
                     ON CONFLICT (alert_key) DO UPDATE SET severity = EXCLUDED.severity, message = EXCLUDED.message, last_seen_at = now(), active = TRUE""",
                  (key, kind, severity, subject, message or f"{kind} de test {key}"))


def engine_resolve(key):
    with pg_connect("analytics_writer") as c:
        c.execute("UPDATE alerts SET active = FALSE WHERE alert_key = %s AND active", (key,))


def su(sql, params=()):
    with pg_superuser() as c:
        c.autocommit = True
        cur = c.execute(sql, params)
        return cur.fetchall() if cur.description else None


def incidents(key):
    return su("SELECT id, resolved_at IS NULL, handling_state, occurrences FROM analytics.alert_incidents WHERE alert_key = %s ORDER BY id", (key,))


def outbox(key, transition=None):
    return su("""SELECT n.status, n.recipient, n.transition, n.attempts FROM analytics.notification_outbox n JOIN analytics.alert_incidents i ON i.id = n.incident_id
                 WHERE i.alert_key = %s AND n.recipient LIKE 'tst-%%' AND (%s::text IS NULL OR n.transition = %s) ORDER BY n.id""", (key, transition, transition))


def api(method, path, token, headers=None, **kw):
    return httpx.request(method, f"{INSIGHTS}{path}", headers={**auth(token), **(headers or {})}, timeout=30, **kw)


def subscribe(tokens, team="logistics", types=("LOW_STOCK",), severity="WARNING", **kw):
    email = f"tst-{uuid.uuid4().hex[:10]}@reloop.example"
    r = api("POST", "/v1/alert-subscriptions", tokens["admin"], json={"team": team, "email": email, "alert_types": list(types), "min_severity": severity, **kw})
    assert r.status_code == 201, r.text
    return email, r.json()["id"]


def mails_to(address):
    r = httpx.get(f"{MAILPIT}/api/v1/search", params={"query": f"to:{address}"}, timeout=15)
    return r.json().get("messages", [])


def wait_mails(address, count=1, timeout=90):
    deadline = time.time() + timeout
    while time.time() < deadline:
        m = mails_to(address)
        if len(m) >= count:
            return m
        time.sleep(3)
    raise AssertionError(f"{len(mails_to(address))} message(s) reçu(s) pour {address}, {count} attendu(s)")


def message(mail_id):
    return httpx.get(f"{MAILPIT}/api/v1/message/{mail_id}", timeout=15).json()


def incident_id(key):
    return incidents(key)[-1][0]


# ---- 1. ouverture, destinataires, contenu -----------------------------------------------------------------------------------------------------------------
def test_a_new_condition_opens_one_incident_and_mails_only_the_matching_subscribers(tokens):
    key, subject = new_key()
    to_log, _ = subscribe(tokens, "logistics", ("LOW_STOCK",), "WARNING")
    to_crit, _ = subscribe(tokens, "logistics", ("LOW_STOCK",), "CRITICAL")           # sévérité minimale trop haute pour un avertissement
    to_pay, _ = subscribe(tokens, "admin", ("PAYMENT_FAILURE",), "INFO")              # autre type
    engine_raise(key, severity="WARNING", subject=subject, message=f"Référence {subject}: 2 unité(s) disponible(s) (seuil d'alerte 5).")
    inc = incidents(key)
    assert len(inc) == 1 and inc[0][1] is True and inc[0][2] == "UNACKNOWLEDGED"
    assert [r[1] for r in outbox(key)] == [to_log], "une seule notification : la file est écrite dans la transaction du moteur, pour les abonnés concernés seulement"
    mail = wait_mails(to_log)[0]
    full = message(mail["ID"])
    ref = f"ALERT-{inc[0][0]}"
    assert ref in full["Subject"] and "avertissement" in full["Subject"] and "Stock bas" in full["Subject"]
    body = full["Text"]
    for part in (ref, "Stock bas", "avertissement", subject, "2 unité(s) disponible(s)", "Action attendue", "Équipe responsable : logistics", f"/alerts?incident={inc[0][0]}"):
        assert part in body, part
    for forbidden in ("eyJ", "Bearer", "access_token", "token="):
        assert forbidden not in body, "aucun jeton dans le message ni dans le lien"
    assert mails_to(to_crit) == [] and mails_to(to_pay) == []


# ---- 2. événement dupliqué : rien de nouveau ---------------------------------------------------------------------------------------------------------------
def test_a_duplicated_event_opens_no_new_incident_and_sends_no_extra_mail(tokens):
    key, subject = new_key()
    to, _ = subscribe(tokens)
    engine_raise(key, subject=subject)
    wait_mails(to)
    for _ in range(5):
        engine_raise(key, subject=subject)                                              # rejeu, doublon, redémarrage du moteur : même fait
    inc = incidents(key)
    assert len(inc) == 1 and inc[0][3] == 6, "un seul incident, six occurrences comptées"
    assert len(outbox(key)) == 1
    time.sleep(12)                                                                     # le worker a eu le temps de se tromper
    assert len(mails_to(to)) == 1


# ---- 3. résolution (historique intact) et 4. réapparition (nouvel incident) --------------------------------------------------------------------------------
def test_resolution_keeps_the_history_and_a_reappearance_opens_a_new_incident(tokens):
    key, subject = new_key()
    to, _ = subscribe(tokens)
    engine_raise(key, subject=subject)
    first = incident_id(key)
    assert api("POST", f"/v1/alert-incidents/{first}/acknowledge", tokens["logistics"]).status_code == 200
    assert api("POST", f"/v1/alert-incidents/{first}/comment", tokens["logistics"], json={"text": "J'appelle le fournisseur"}).status_code == 200
    engine_resolve(key)
    inc = incidents(key)
    assert inc[0][1] is False, "condition résolue"
    d = api("GET", f"/v1/alert-incidents/{first}", tokens["logistics"]).json()
    assert d["condition"] == "RESOLVED" and [e["kind"] for e in d["events"]] == ["OPENED", "ACKNOWLEDGED", "COMMENTED", "RESOLVED"], "acquittement et commentaire conservés"
    assert d["handling"] == "ACKNOWLEDGED"
    wait_mails(to, 2)
    assert any("Alerte résolue" in m["Subject"] for m in mails_to(to))
    # réapparition ultérieure : NOUVEL incident, nouvel e-mail, ancien incident inchangé
    engine_raise(key, subject=subject)
    inc = incidents(key)
    assert len(inc) == 2 and inc[1][1] is True and inc[1][0] != first
    wait_mails(to, 3)
    assert api("GET", f"/v1/alert-incidents/{first}", tokens["logistics"]).json()["condition"] == "RESOLVED"


# ---- 5/6. condition et traitement sont deux choses ; droits positifs et négatifs ; journal -----------------------------------------------------------------------
def test_handling_never_changes_the_condition_and_an_override_stays_visible(tokens):
    key, subject = new_key()
    engine_raise(key, severity="CRITICAL", subject=subject)
    i = incident_id(key)
    ack = api("POST", f"/v1/alert-incidents/{i}/acknowledge", tokens["logistics"]).json()
    assert ack["condition"] == "ACTIVE" and ack["handling"] == "ACKNOWLEDGED", "acquitter ne répare pas le stock"
    assign = api("POST", f"/v1/alert-incidents/{i}/assign", tokens["logistics"], json={"assignee": "Louis", "team": "logistics"}).json()
    assert assign["handling"] == "ASSIGNED" and assign["assignee"] == "Louis" and assign["team"] == "logistics" and assign["condition"] == "ACTIVE"
    assert api("POST", f"/v1/alert-incidents/{i}/assign", tokens["logistics"], json={}).status_code == 422
    later = (datetime.now(timezone.utc) + timedelta(hours=2)).isoformat()
    assert api("POST", f"/v1/alert-incidents/{i}/defer", tokens["logistics"], json={"until": later, "reason": "livraison attendue"}).json()["handling"] == "DEFERRED"
    for bad in ((datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat(), (datetime.now(timezone.utc) + timedelta(days=9)).isoformat(), "2030-01-01T00:00:00"):
        assert api("POST", f"/v1/alert-incidents/{i}/defer", tokens["logistics"], json={"until": bad, "reason": "x"}).status_code == 422, bad
    # dérogation : la logistique ne peut pas écarter une condition active ; l'administration le peut, avec un motif, et l'alerte RESTE visible comme condition active
    r = api("POST", f"/v1/alert-incidents/{i}/dismiss", tokens["logistics"], json={"reason": "on s'en occupe"})
    assert r.status_code == 403
    assert api("POST", f"/v1/alert-incidents/{i}/dismiss", tokens["admin"], json={}).status_code == 422, "motif obligatoire"
    d = api("POST", f"/v1/alert-incidents/{i}/dismiss", tokens["admin"], json={"reason": "stock géré hors plateforme"}).json()
    assert d["condition"] == "ACTIVE" and d["dismissed"]["while_condition_active"] is True and d["dismissed"]["reason"] == "stock géré hors plateforme"
    listed = api("GET", "/v1/alert-incidents", tokens["admin"], params={"state": "open", "q": f"ALERT-{i}"}).json()
    assert [x["id"] for x in listed["items"]] == [i] and listed["counters"]["dismissed_while_active"] >= 1, "une fermeture manuelle ne masque pas une condition encore active"
    kinds = [e["kind"] for e in d["events"]]
    assert kinds == ["OPENED", "ACKNOWLEDGED", "ASSIGNED", "DEFERRED", "DISMISSED"] and all(e["actor_role"] for e in d["events"])
    assert d["events"][1]["actor_role"] == "logistics" and d["events"][4]["actor_role"] == "admin"


def test_rights_by_role_and_by_type_are_enforced_by_the_api(tokens):
    stock, subject = new_key()
    pay, _ = new_key("PAYMENT")
    engine_raise(stock, subject=subject)
    engine_raise(pay, kind="PAYMENT_FAILURE", severity="CRITICAL", subject="2026-12-10T10:00")
    s_id, p_id = incident_id(stock), incident_id(pay)
    # la logistique voit et traite le stock, ne voit pas les paiements (introuvables), ne les traite pas
    assert api("GET", f"/v1/alert-incidents/{s_id}", tokens["logistics"]).status_code == 200
    assert api("GET", f"/v1/alert-incidents/{p_id}", tokens["logistics"]).status_code == 404
    assert api("POST", f"/v1/alert-incidents/{p_id}/acknowledge", tokens["logistics"]).status_code == 404
    types = {x["type"] for x in api("GET", "/v1/alert-incidents", tokens["logistics"], params={"page_size": 100}).json()["items"]}
    assert types <= {"LOW_STOCK", "WAREHOUSE_SATURATION"}
    assert api("GET", "/v1/alert-incidents", tokens["logistics"], params={"type": "PAYMENT_FAILURE"}).status_code == 404
    # l'analyse lit tout, n'agit sur rien, et ne voit ni adresses ni états d'envoi
    d = api("GET", f"/v1/alert-incidents/{s_id}", tokens["analyst"]).json()
    assert d["can_handle"] is False and d["notifications"] is None
    assert api("GET", f"/v1/alert-incidents/{p_id}", tokens["analyst"]).status_code == 200
    for action in ("acknowledge", "assign", "comment", "defer", "dismiss"):
        body = {"assign": {"team": "logistics"}, "comment": {"text": "x"}, "defer": {"until": "2099-01-01T00:00:00+00:00", "reason": "x"}, "dismiss": {"reason": "x"}}.get(action)
        assert api("POST", f"/v1/alert-incidents/{s_id}/{action}", tokens["analyst"], json=body).status_code == 403, action
    # l'administration traite tout
    assert api("POST", f"/v1/alert-incidents/{p_id}/acknowledge", tokens["admin"]).json()["handling"] == "ACKNOWLEDGED"
    # client, livreur, commercial, responsable catalogue : aucun accès au centre interne
    for who in ("customer", "courier", "sales", "catalog_manager"):
        assert api("GET", "/v1/alert-incidents", tokens[who]).status_code == 403, who
        assert api("GET", f"/v1/alert-incidents/{s_id}", tokens[who]).status_code == 403, who
        assert api("POST", f"/v1/alert-incidents/{s_id}/acknowledge", tokens[who]).status_code == 403, who
        assert api("GET", "/v1/alert-subscriptions", tokens[who]).status_code == 403, who
    assert httpx.get(f"{INSIGHTS}/v1/alert-incidents", timeout=30).status_code == 401
    # par la passerelle publique, mêmes règles
    assert httpx.get(f"{GATEWAY}/v1/alert-incidents", headers=auth(tokens["customer"]), timeout=30).status_code == 403
    assert httpx.get(f"{GATEWAY}/v1/alert-incidents", headers=auth(tokens["logistics"]), timeout=30).status_code == 200


def test_every_human_action_can_be_replayed_without_a_second_effect(tokens):
    key, subject = new_key()
    engine_raise(key, subject=subject)
    i = incident_id(key)
    for _ in range(2):
        assert api("POST", f"/v1/alert-incidents/{i}/acknowledge", tokens["logistics"]).status_code == 200
    for _ in range(2):
        assert api("POST", f"/v1/alert-incidents/{i}/assign", tokens["logistics"], json={"assignee": "Louis"}).status_code == 200
    until = (datetime.now(timezone.utc) + timedelta(hours=3)).replace(microsecond=0).isoformat()
    for _ in range(2):
        assert api("POST", f"/v1/alert-incidents/{i}/defer", tokens["logistics"], json={"until": until, "reason": "attente"}).status_code == 200
    k = "cm-" + uuid.uuid4().hex
    for _ in range(2):
        assert api("POST", f"/v1/alert-incidents/{i}/comment", tokens["logistics"], json={"text": "note"}, headers={"Idempotency-Key": k}).status_code == 200
    for _ in range(2):
        assert api("POST", f"/v1/alert-incidents/{i}/dismiss", tokens["admin"], json={"reason": "motif"}).status_code == 200
    kinds = [e["kind"] for e in api("GET", f"/v1/alert-incidents/{i}", tokens["admin"]).json()["events"]]
    assert kinds == ["OPENED", "ACKNOWLEDGED", "ASSIGNED", "DEFERRED", "COMMENTED", "DISMISSED"], kinds


def test_a_resolved_condition_leaves_nothing_to_treat_but_stays_commentable(tokens):
    key, subject = new_key()
    engine_raise(key, subject=subject)
    i = incident_id(key)
    engine_resolve(key)
    assert api("POST", f"/v1/alert-incidents/{i}/acknowledge", tokens["logistics"]).status_code == 409
    assert api("POST", f"/v1/alert-incidents/{i}/assign", tokens["logistics"], json={"team": "logistics"}).status_code == 409
    assert api("POST", f"/v1/alert-incidents/{i}/comment", tokens["logistics"], json={"text": "retour d'expérience"}).status_code == 200


def test_a_deferral_that_expires_gives_the_incident_back_to_the_team(tokens):
    key, subject = new_key()
    engine_raise(key, subject=subject)
    i = incident_id(key)
    later = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
    assert api("POST", f"/v1/alert-incidents/{i}/defer", tokens["logistics"], json={"until": later, "reason": "x"}).status_code == 200
    su("UPDATE analytics.alert_incidents SET deferred_until = now() - interval '1 second' WHERE id = %s", (i,))
    assert api("GET", f"/v1/alert-incidents/{i}", tokens["logistics"]).json()["handling"] == "UNACKNOWLEDGED", "la lecture ne ment pas dans l'intervalle"
    deadline = time.time() + 30
    while time.time() < deadline and su("SELECT handling_state FROM analytics.alert_incidents WHERE id = %s", (i,))[0][0] != "UNACKNOWLEDGED":
        time.sleep(2)
    assert su("SELECT handling_state, deferred_until IS NULL FROM analytics.alert_incidents WHERE id = %s", (i,))[0] == ("UNACKNOWLEDGED", True), "le worker rend l'incident à l'équipe"


# ---- abonnements -----------------------------------------------------------------------------------------------------------------------------------
def test_subscriptions_are_admin_only_validated_and_a_deactivated_one_receives_nothing(tokens):
    good = f"tst-{uuid.uuid4().hex[:10]}@reloop.example"
    body = {"team": "logistics", "email": good, "alert_types": ["LOW_STOCK"], "min_severity": "WARNING"}
    assert api("POST", "/v1/alert-subscriptions", tokens["logistics"], json=body).status_code == 403
    for bad in ({**body, "email": "pas-une-adresse"}, {**body, "email": "a@b"}, {**body, "team": "inconnue"}, {**body, "alert_types": ["AUTRE"]}, {**body, "min_severity": "ENORME"}, {**body, "remind_after_min": 1}):
        assert api("POST", "/v1/alert-subscriptions", tokens["admin"], json=bad).status_code == 422, bad
    created = api("POST", "/v1/alert-subscriptions", tokens["admin"], json=body)
    assert created.status_code == 201 and created.json()["active"] is True and created.json()["synthetic"] is False
    assert api("POST", "/v1/alert-subscriptions", tokens["admin"], json=body).status_code == 409, "une adresse n'est abonnée qu'une fois par équipe"
    sub_id = created.json()["id"]
    assert good in [s["email"] for s in api("GET", "/v1/alert-subscriptions", tokens["admin"]).json()]
    assert api("PUT", f"/v1/alert-subscriptions/{sub_id}/active", tokens["admin"], json={"active": False}).json()["active"] is False
    key, subject = new_key()
    engine_raise(key, subject=subject)
    assert [r for r in outbox(key) if r[1] == good] == [], "un abonnement désactivé ne reçoit rien"
    assert api("PUT", "/v1/alert-subscriptions/999999999/active", tokens["admin"], json={"active": True}).status_code == 404


# ---- rappels bornés ---------------------------------------------------------------------------------------------------------------------------------
def test_reminders_are_bounded_and_stop_once_the_incident_is_acknowledged(tokens):
    key, subject = new_key()
    to, _ = subscribe(tokens, remind_after_min=5)
    engine_raise(key, subject=subject)
    i = incident_id(key)
    wait_mails(to, 1)
    for n in range(1, 5):                                                              # le temps passe : opened_at et dernier rappel reculent
        su("UPDATE analytics.alert_incidents SET opened_at = opened_at - interval '10 minutes', last_reminder_at = last_reminder_at - interval '10 minutes' WHERE id = %s", (i,))
        time.sleep(7)
    reminders = outbox(key, "REMINDER")
    assert len(reminders) == 2, "deux rappels au plus, quel que soit le temps écoulé"
    wait_mails(to, 3)
    assert su("SELECT reminders_sent FROM analytics.alert_incidents WHERE id = %s", (i,))[0][0] == 2
    # un incident acquitté ne rappelle plus
    key2, subject2 = new_key()
    to2, _ = subscribe(tokens, remind_after_min=5)
    engine_raise(key2, subject=subject2)
    i2 = incident_id(key2)
    api("POST", f"/v1/alert-incidents/{i2}/acknowledge", tokens["logistics"])
    su("UPDATE analytics.alert_incidents SET opened_at = opened_at - interval '60 minutes' WHERE id = %s", (i2,))
    time.sleep(12)
    assert outbox(key2, "REMINDER") == []


# ---- panne du serveur SMTP : le moteur n'est pas ralenti, rien n'est perdu --------------------------------------------------------------------------------
def test_an_smtp_outage_neither_blocks_the_engine_nor_loses_the_notification(tokens):
    to, _ = subscribe(tokens)
    subprocess.run(["docker", "stop", "reloop-market-mailpit-1"], capture_output=True, timeout=60)
    try:
        key, subject = new_key()
        start = time.time()
        engine_raise(key, subject=subject)
        assert time.time() - start < 3, "l'écriture du moteur ne dépend pas de SMTP"
        assert incidents(key)[0][1] is True and [r[0] for r in outbox(key)] == ["PENDING"]
        err = None                                   # une VRAIE tentative ratée de CE destinataire (les abonnés de démonstration ont leurs propres lignes)
        deadline = time.time() + 90
        while time.time() < deadline and not err:
            rows = su("SELECT n.last_error FROM analytics.notification_outbox n JOIN analytics.alert_incidents i ON i.id = n.incident_id WHERE i.alert_key = %s AND n.recipient = %s", (key, to))
            err = rows[0][0] if rows else None
            time.sleep(2)
        assert err and ("Refused" in err or "gaierror" in err or "Error" in err), err
        row = outbox(key)[0]
        assert row[0] in ("PENDING", "SENDING") and row[3] >= 1, "tentative comptée, notification toujours en attente"
    finally:
        subprocess.run(["docker", "start", "reloop-market-mailpit-1"], capture_output=True, timeout=60)
    deadline = time.time() + 240
    while time.time() < deadline and outbox(key)[0][0] != "SENT":
        time.sleep(5)
    assert outbox(key)[0][0] == "SENT" and outbox(key)[0][3] >= 2, "reprise après le retour de SMTP, sans doublon"
    assert len(wait_mails(to)) == 1


# ---- historique des notifications -------------------------------------------------------------------------------------------------------------------
def test_the_team_sees_the_notification_history_with_its_state(tokens):
    key, subject = new_key()
    to, _ = subscribe(tokens)
    engine_raise(key, subject=subject)
    i = incident_id(key)
    wait_mails(to)
    deadline = time.time() + 30
    while time.time() < deadline and outbox(key)[0][0] != "SENT":
        time.sleep(2)
    d = api("GET", f"/v1/alert-incidents/{i}", tokens["logistics"]).json()
    mine = [n for n in d["notifications"] if n["recipient"] == to]
    assert len(mine) == 1 and mine[0]["status"] == "SENT" and mine[0]["transition"] == "OPENED" and mine[0]["transport"] == "capture" and mine[0]["team"] == "logistics"


# ---- le déclencheur est indépendant du moteur : une alerte de test écrite par un autre moteur donne le même cycle de vie ----------------------------------
def test_the_lifecycle_is_the_same_whichever_engine_writes_the_alert(tokens):
    key, subject = new_key()
    to, _ = subscribe(tokens)
    with pg_connect("analytics_writer") as c:                                          # écriture « moteur B » : insertion directe, sans ON CONFLICT
        c.execute("INSERT INTO alerts (alert_key, alert_type, severity, subject, message, raised_at, active) VALUES (%s, 'LOW_STOCK', 'WARNING', %s, 'moteur B', now(), TRUE)", (key, subject))
    assert len(incidents(key)) == 1 and len(outbox(key)) == 1
    wait_mails(to)
    # les tables d'incidents ne sont pas écrites par le rôle du pipeline : seul le déclencheur (propriétaire du schéma) le fait
    with pg_connect("analytics_writer") as c:
        with pytest.raises(Exception):
            c.execute("UPDATE alert_incidents SET handling_state = 'ACKNOWLEDGED'")
        c.rollback()
    json.dumps(incidents(key), default=str)


# ---- envois simultanés : chaque action humaine n'a qu'un effet ---------------------------------------------------------------------------------------------
def _kinds(i):
    return [r[0] for r in su("SELECT kind FROM analytics.alert_events WHERE incident_id = %s ORDER BY id", (i,))]


def test_human_actions_sent_at_once_act_once(tokens):
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from burst import burst

    key, subject = new_key()
    engine_raise(key, subject=subject)
    i = incident_id(key)
    _, codes = burst(lambda: api("POST", f"/v1/alert-incidents/{i}/acknowledge", tokens["logistics"]))
    assert set(codes) == {200} and _kinds(i).count("ACKNOWLEDGED") == 1, codes
    _, codes = burst(lambda: api("POST", f"/v1/alert-incidents/{i}/assign", tokens["logistics"], json={"assignee": "Louis", "team": "logistics"}))
    assert set(codes) == {200} and _kinds(i).count("ASSIGNED") == 1, codes
    until = (datetime.now(timezone.utc) + timedelta(hours=3)).replace(microsecond=0).isoformat()
    _, codes = burst(lambda: api("POST", f"/v1/alert-incidents/{i}/defer", tokens["logistics"], json={"until": until, "reason": "attente"}))
    assert set(codes) == {200} and _kinds(i).count("DEFERRED") == 1, codes
    k = "burst-" + uuid.uuid4().hex
    _, codes = burst(lambda: api("POST", f"/v1/alert-incidents/{i}/comment", tokens["logistics"], json={"text": "même note"}, headers={"Idempotency-Key": k}))
    assert set(codes) == {200} and _kinds(i).count("COMMENTED") == 1, codes
    _, codes = burst(lambda: api("POST", f"/v1/alert-incidents/{i}/dismiss", tokens["admin"], json={"reason": "motif"}))
    assert set(codes) == {200} and _kinds(i).count("DISMISSED") == 1, codes


def test_the_same_subscription_created_at_once_is_created_once(tokens):
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from burst import burst

    body = {"team": "logistics", "email": f"tst-{uuid.uuid4().hex[:10]}@reloop.example", "alert_types": ["LOW_STOCK"], "min_severity": "WARNING"}
    _, codes = burst(lambda: api("POST", "/v1/alert-subscriptions", tokens["admin"], json=body))
    assert codes.count(201) == 1 and set(codes) <= {201, 409}, codes
    assert su("SELECT count(*) FROM analytics.alert_subscriptions WHERE email = %s", (body["email"],))[0][0] == 1

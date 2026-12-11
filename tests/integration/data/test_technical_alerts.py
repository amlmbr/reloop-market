"""Observabilité du worker de notifications et d'Airflow, alertes TECHNIQUES distinctes des alertes MÉTIER (ADR-037), et scénario de panne réelle du worker.

  * la supervision voit le worker, la file, Airflow (battement de l'ordonnanceur) ; toutes les règles Grafana sont des alertes techniques routées par équipe vers le serveur de capture ;
  * PANNE DU WORKER (vraie) : on arrête le conteneur ; une alerte métier survient pendant la panne : sa notification reste EN FILE (aucune perte, aucun e-mail), l'alerte TECHNIQUE
    « worker arrêté » est envoyée à l'équipe plateforme (capture), puis au redémarrage la notification métier part UNE seule fois ; l'alerte technique ne crée aucun incident métier.
Les e-mails ne partent que vers le serveur de capture (Mailpit) ; adresses d'équipe de démonstration en `@reloop.example`.
"""
import os
import time
import uuid
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from conftest import COMPOSE, ROOT, analytics, docker, kc, wait_until  # noqa: F401
from test_warehouse_saturation import BASE, incidents, mails, purge_synthetic, send, subscribe

PROM = f"http://127.0.0.1:{os.environ.get('PROMETHEUS_PORT', '19090')}"
RULES = ROOT / "Backend" / "observability" / "grafana" / "provisioning" / "alerting" / "rules.yml"
CONTACTS = ROOT / "Backend" / "observability" / "grafana" / "provisioning" / "alerting" / "contact-points.yml"


def prom(query: str) -> list[dict]:
    return httpx.get(f"{PROM}/api/v1/query", params={"query": query}, timeout=20).json()["data"]["result"]


def scalar(query: str) -> float | None:
    r = prom(query)
    return float(r[0]["value"][1]) if r else None


@pytest.fixture(scope="module")
def admin_token():
    return kc.login("reloop-admin-web", "admin.demo", kc.seed_password()).access_token


@pytest.fixture(scope="module", autouse=True)
def restore_worker_and_purge():
    yield
    docker("compose", "--profile", "core", "--profile", "data", "start", "notification-worker", check=False)    # la panne simulée ne doit jamais survivre au test
    purge_synthetic()


def test_the_worker_and_airflow_are_observed_and_every_rule_is_a_routed_technical_alert():
    import yaml
    up = {r["metric"]["job"]: r["value"][1] for r in prom('up{job=~"notification-worker|airflow-statsd"}')}
    assert up == {"notification-worker": "1", "airflow-statsd": "1"}, up
    assert scalar("reloop_notification_worker_last_successful_tick_timestamp_seconds") is not None
    assert (scalar("time() - max(reloop_notification_worker_last_successful_tick_timestamp_seconds)") or 0) < 60, "le worker achève un tour toutes les quelques secondes"
    assert scalar("sum(increase(airflow_scheduler_heartbeat[3m]))") >= 1, "l'ordonnanceur Airflow émet des battements"
    assert {r["metric"]["status"] for r in prom("reloop_notification_queue_depth")} >= {"PENDING", "SENT", "FAILED", "UNCERTAIN"}
    assert prom('reloop_notifications_total{outcome="failed"}'), "le compteur d'échecs existe dès le départ (son premier incrément est visible)"
    rules = yaml.safe_load(RULES.read_text(encoding="utf-8"))["groups"][0]["rules"]
    assert {r["labels"]["kind"] for r in rules} == {"technical"} and {r["labels"]["team"] for r in rules} <= {"platform", "data"}
    uids = {r["uid"] for r in rules}
    assert {"reloop-worker-down", "reloop-worker-queue-stalled", "reloop-worker-ticks-stale", "reloop-airflow-heartbeat", "reloop-airflow-task-failures", "reloop-flink-job-not-running"} <= uids
    business = ("stock", "saturation", "paiement", "commande")
    assert not [r["title"] for r in rules if any(w in r["title"].lower() for w in business)], "aucune règle métier dans la supervision technique"
    contacts = yaml.safe_load(CONTACTS.read_text(encoding="utf-8"))["contactPoints"]
    assert {a for c in contacts for rc in c["receivers"] for a in rc["settings"]["addresses"].split(";")} == {"plateforme@reloop.example", "donnees@reloop.example"}


def test_a_stopped_worker_keeps_business_notifications_queued_and_alerts_the_platform_team(admin_token):
    w = BASE + 20
    address = f"tst-sat-{uuid.uuid4().hex[:8]}@reloop.example"
    subscribe({"admin": admin_token}, address)
    started = datetime.now(timezone.utc) - timedelta(seconds=2)
    stopped = docker("compose", "--profile", "core", "--profile", "data", "stop", "notification-worker", check=False)
    assert stopped.returncode == 0, stopped.stderr
    send(w, 951, at=datetime.now(timezone.utc))                                              # alerte MÉTIER pendant la panne
    inc = wait_until(lambda: incidents(w), 90, interval=1, what="incident de saturation créé malgré la panne du worker")
    pending = wait_until(lambda: analytics("SELECT status FROM notification_outbox o JOIN alert_subscriptions s ON s.id = o.subscription_id WHERE s.email = %s AND o.incident_id = %s", (address, inc[0][0])),
                         60, interval=2, what="notification métier mise en file")
    assert pending == [("PENDING",)], pending

    def technical_mail():
        return [m for m in mails("to:plateforme@reloop.example") if "Worker de notifications arrêté" in m["Subject"]
                and datetime.fromisoformat(m["Created"].replace("Z", "+00:00")) >= started]
    sent = wait_until(technical_mail, 240, interval=5, what="e-mail d'alerte TECHNIQUE « worker arrêté » à l'équipe plateforme")
    assert sent[0]["Subject"].startswith("[TECHNIQUE · plateforme]")
    assert not mails(f"to:{address}"), "la notification métier n'est pas partie : le worker est arrêté (elle attend en file)"
    assert analytics("SELECT count(*) FROM alert_incidents WHERE alert_key ILIKE '%%worker%%' OR alert_key ILIKE '%%airflow%%' OR alert_key ILIKE '%%flink%%'") == [(0,)], "une alerte technique n'entre jamais dans le centre d'alertes métier"

    docker("compose", "--profile", "core", "--profile", "data", "start", "notification-worker")
    delivered = wait_until(lambda: [m for m in mails(f"to:{address}") if f"ALERT-{inc[0][0]}" in m["Subject"]], 120, interval=3, what="notification métier envoyée au redémarrage")
    time.sleep(15)
    assert len([m for m in mails(f"to:{address}") if f"ALERT-{inc[0][0]}" in m["Subject"]]) == 1 == len(delivered), "un seul e-mail : ni perte ni doublon après la reprise"
    assert analytics("SELECT status FROM notification_outbox o JOIN alert_subscriptions s ON s.id = o.subscription_id WHERE s.email = %s", (address,)) == [("SENT",)]
    wait_until(lambda: scalar('max(up{job="notification-worker"})') == 1.0, 90, interval=3, what="worker de nouveau supervisé")

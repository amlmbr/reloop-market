"""Rapport hebdomadaire : correction tardive de bout en bout et échec RÉEL d'une tâche Airflow (ADR-035, ADR-037).

  * CORRECTION TARDIVE, sur un jeu de données ISOLÉ (une table Delta de test et une semaine ancienne sans donnée réelle : la zone `curated` réelle n'est jamais touchée) : le vrai job Spark
    publie la révision 1 ; un paiement arrive APRÈS la publication avec une date DANS la semaine ; le même job publie la révision 2 avec le détail du changement ; les exports sont
    reconstruits et relus ; UN seul e-mail de correction part ; une troisième exécution ne change rien et n'envoie rien ;
  * ÉCHEC RÉEL D'EXPORT : le droit de lecture des exports est retiré au rôle d'Airflow (panne réelle de la tâche `make_exports`, après la reprise automatique) ; la demande passe à FAILED,
    AUCUN e-mail de succès n'est envoyé, l'alerte TECHNIQUE part vers l'équipe données ; le droit est rétabli et la même demande aboutit.
Chemin réel : API -> demande -> DAG de relève -> DAG du rapport -> Spark -> contrôles -> exports -> notification (serveur de capture).
"""
import json
import subprocess
import time
import uuid
from datetime import date, datetime, timezone

import httpx
import pyarrow as pa
import pytest
from deltalake import write_deltalake
from pyarrow import fs

from conftest import MINIO, analytics, delta, pg_superuser, storage_options, wait_until
from http_checks import read_json
from test_weekly_report import RECIPIENT, SCHEDULER, WEEK_ZERO, airflow, api, emails_for, reporting_stack, tokens  # noqa: F401  (fixtures du module de référence)

PROM = "http://127.0.0.1:19090"
MAILPIT = "http://127.0.0.1:18025"
INSIGHTS = "http://127.0.0.1:8005"
OLD_WEEK = date(2025, 3, 3)                       # semaine 2025-W10 : aucune donnée réelle
LABEL = "2025-W10"
PACKAGES = "io.delta:delta-spark_2.13:4.0.1,org.apache.hadoop:hadoop-aws:3.4.1"


def ts(day: str, hhmm: str) -> datetime:
    return datetime.fromisoformat(f"{day}T{hhmm}:00+00:00")


def event(event_id, etype, at, order_id, *, total=None, amount=None, correlation=None, payload=None, ingested=None, late=False):
    return {"event_id": event_id, "event_type": etype, "schema_version": 1, "occurred_at": at, "aggregate_id": f"order-{order_id}", "correlation_id": correlation,
            "payload": json.dumps(payload or {}), "synthetic": False, "order_id": order_id, "customer_code": "CUST-TEST", "total_cents": total, "amount_cents": amount, "items_count": 1,
            "product_id": None, "warehouse_id": None, "quantity_delta": None, "reserved_delta": None, "movement_type": None, "topic": "reloop.orders.events", "kafka_partition": 0,
            "kafka_offset": abs(hash(event_id)) % 10_000_000, "ingested_at": ingested or at, "is_late": late}


def order_with_payment(n: int, order_id: int, cents: int, day: str, **kw):
    cid = f"corr-{n}"
    return [event(f"hermetic-o{n}", "order.created", ts(day, "10:00"), order_id, total=cents, correlation=cid, payload={"currency": "EUR"}, **kw),
            event(f"hermetic-p{n}", "payment.succeeded", ts(day, "10:05"), order_id, amount=cents, correlation=cid, payload={"payment_id": f"pay-{n}", "provider": "STRIPE", "currency": "EUR"}, **kw)]


def spark_job(env: dict[str, str], run_id: str) -> dict:
    cmd = ["docker", "exec", *[a for k, v in env.items() for a in ("-e", f"{k}={v}")], SCHEDULER, "spark-submit", "--master", "local[2]", "--driver-memory", "1g", "--conf", "spark.jars.ivy=/opt/ivy",
           "--packages", PACKAGES, "/opt/airflow/dags/reloop_reporting/weekly_revenue_job.py", "--week-start", OLD_WEEK.isoformat(), "--run-id", run_id, "--trigger", "MANUAL"]
    out = subprocess.run(cmd, capture_output=True, text=True, timeout=600, encoding="utf-8")
    line = next((ln for ln in out.stdout.splitlines() if ln.startswith("RAPPORT ")), None)
    assert out.returncode == 0 and line, out.stderr[-1500:]
    return json.loads(line[len("RAPPORT "):])


PROBE = """
import json, sys
sys.path.insert(0, "/opt/airflow/dags")
from reloop_reporting import exports, notify, store
conn = store.connect()
rid = int(sys.argv[1])
report = store.load_report(conn, rid)
files = exports.build_all(report)
exports.verify(files, report)
store.save_files(conn, rid, files)
res = notify.notify(conn, rid, report, "REVISION" if report["supersedes_id"] else "NEW", report.get("change_summary"))
print("PROBE " + json.dumps({"files": sorted(files), "notified": [r.get("status") for r in res]}))
"""


def exports_and_notification(report_id: int) -> dict:
    out = airflow("python", "-c", PROBE, str(report_id), timeout=300)
    line = next((ln for ln in out.stdout.splitlines() if ln.startswith("PROBE ")), None)
    assert out.returncode == 0 and line, out.stderr[-1500:]
    return json.loads(line[len("PROBE "):])


@pytest.fixture()
def sandbox():
    run = uuid.uuid4().hex[:8]
    base = f"_tests/{run}"
    paths = {"RELOOP_CURATED_PATH": f"s3a://curated/{base}/events", "RELOOP_WEEKLY_PATH": f"s3a://consumption/{base}/weekly_revenue", "RELOOP_DAILY_PATH": f"s3a://consumption/{base}/weekly_revenue_daily"}
    opts = storage_options()
    seed = delta("curated", "events").to_pyarrow_dataset().schema
    rows = order_with_payment(1, 7001, 5000, "2025-03-04") + order_with_payment(2, 7002, 3000, "2025-03-04")
    write_deltalake(f"s3://curated/{base}/events", pa.Table.from_pylist(rows, schema=seed), storage_options=opts)
    clean_db(); yield {"run": run, "base": base, "env": paths, "schema": seed, "opts": opts}
    clean_db()
    s3 = fs.S3FileSystem(endpoint_override=MINIO.replace("http://", ""), access_key=opts["AWS_ACCESS_KEY_ID"], secret_key=opts["AWS_SECRET_ACCESS_KEY"], scheme="http")
    for bucket in ("curated", "consumption"):
        try:
            s3.delete_dir(f"{bucket}/{base}")
        except OSError:
            pass


def clean_db():
    with pg_superuser() as c:
        c.execute("SET search_path = analytics")
        c.execute("DELETE FROM weekly_revenue_reports WHERE week_start = %s", (OLD_WEEK,))
        c.commit()


def test_a_late_payment_revises_the_published_report_end_to_end_and_notifies_once(sandbox, reporting_stack):
    first = spark_job(sandbox["env"], "tst-late-1")
    assert (first["outcome"], first["revision"], first["gross_paid_cents"], first["paid_orders"]) == ("CREATED", 1, 8000, 2), first
    done = exports_and_notification(first["report_id"])
    assert done["files"] == ["csv", "pdf", "xlsx"] and done["notified"] == ["SENT"]
    wait_until(lambda: len(emails_for(LABEL)) == 1, 60, interval=2, what="e-mail de publication reçu par le serveur de capture")

    late = order_with_payment(3, 7003, 4500, "2025-03-05", ingested=datetime.now(timezone.utc), late=True)       # daté de la semaine, arrivé maintenant
    write_deltalake(f"s3://curated/{sandbox['base']}/events", pa.Table.from_pylist(late, schema=sandbox["schema"]), mode="append", storage_options=sandbox["opts"])
    second = spark_job(sandbox["env"], "tst-late-2")
    assert (second["outcome"], second["revision"], second["gross_paid_cents"], second["paid_orders"]) == ("REVISED", 2, 12500, 3), second
    assert second["change_summary"]["fields"]["gross_paid_cents"] == {"before": 8000, "after": 12500, "delta": 4500}
    done = exports_and_notification(second["report_id"])
    assert done["files"] == ["csv", "pdf", "xlsx"] and done["notified"] == ["SENT"]
    mails = wait_until(lambda: (m if len(m := emails_for(LABEL)) == 2 else None), 60, interval=2, what="UN e-mail de correction supplémentaire")
    assert any("révis" in s.lower() or "correct" in s.lower() or "rév" in s.lower() for s in mails), mails
    assert analytics("SELECT revision FROM weekly_revenue_reports WHERE week_start = %s ORDER BY revision", (OLD_WEEK,)) == [(1,), (2,)]
    assert analytics("SELECT late_events FROM (SELECT (detail->'quality'->>'late_events')::int AS late_events FROM weekly_revenue_reports WHERE week_start = %s AND revision = 2) q", (OLD_WEEK,)) == [(2,)], \
        "le paiement tardif (et sa commande) sont comptés comme événements tardifs dans la qualité des données"

    third = spark_job(sandbox["env"], "tst-late-3")
    assert (third["outcome"], third["revision"]) == ("UNCHANGED", 2), third
    exports_and_notification(third["report_id"])                                              # la décision d'envoyer vient de la base : tous les destinataires ont déjà reçu cette révision
    time.sleep(8)
    assert len(emails_for(LABEL)) == 2, "une exécution sans changement n'envoie rien"


def test_a_real_export_failure_fails_the_task_sends_no_success_email_and_alerts_the_data_team(tokens, reporting_stack):
    label = "2026-W49"
    with pg_superuser() as c:
        c.execute("SET search_path = analytics")
        grants = {r[0] for r in c.execute("SELECT privilege_type FROM information_schema.role_table_grants WHERE grantee = 'analytics_writer' AND table_name = 'weekly_report_files' AND table_schema = 'analytics'").fetchall()}
    assert "SELECT" in grants, grants
    def calm():
        r = httpx.get(f"{PROM}/api/v1/query", params={"query": "(sum(airflow_ti_failures) or vector(0)) - (sum(airflow_ti_failures offset 5m) or vector(0))"}, timeout=20).json()["data"]["result"]
        return float(r[0]["value"][1]) == 0
    wait_until(calm, 420, interval=10, what="plus aucun échec Airflow récent (la règle technique est revenue au calme : un épisode d'alerte = un e-mail)")
    mails_before = emails_for(label)
    started = datetime.now(timezone.utc)
    failures_before = float(httpx.get(f"{PROM}/api/v1/query", params={"query": "sum(airflow_ti_failures) or vector(0)"}, timeout=20).json()["data"]["result"][0]["value"][1])
    with pg_superuser() as c:
        c.execute("SET search_path = analytics")
        c.execute("REVOKE SELECT ON weekly_report_files FROM analytics_writer")                    # panne RÉELLE : la tâche d'export ne peut plus lire les exports déjà stockés
        c.commit()
    try:
        r = api("POST", "/v1/reports/weekly-revenue/requests", tokens["admin"], json={"week_start": WEEK_ZERO.isoformat()})
        rid = read_json(r, 200, 202)["id"]

        def finished():
            row = next(x for x in read_json(api("GET", "/v1/reports/weekly-revenue/requests?limit=50", tokens["admin"]))["items"] if x["id"] == rid)
            return row if row["status"] in ("DONE", "FAILED") else None
        row = wait_until(finished, 900, interval=10, what="demande terminée (après la reprise automatique de la tâche)")
    finally:
        with pg_superuser() as c:
            c.execute("SET search_path = analytics")
            c.execute("GRANT SELECT ON weekly_report_files TO analytics_writer")
            c.commit()
    assert row["status"] == "FAILED" and "make_exports" in (row.get("outcome") or ""), row
    assert emails_for(label) == mails_before, "un export en échec n'est JAMAIS suivi d'un e-mail de succès"
    failures_after = float(httpx.get(f"{PROM}/api/v1/query", params={"query": "sum(airflow_ti_failures) or vector(0)"}, timeout=20).json()["data"]["result"][0]["value"][1])
    assert failures_after > failures_before, "la mesure Airflow compte l'échec"

    def team_mail():
        msgs = httpx.get(f"{MAILPIT}/api/v1/search", params={"query": "to:donnees@reloop.example"}, timeout=15).json().get("messages", [])
        return [m for m in msgs if "Tâche Airflow en échec" in m["Subject"] and datetime.fromisoformat(m["Created"].replace("Z", "+00:00")) >= started]
    mail = wait_until(team_mail, 300, interval=5, what="alerte TECHNIQUE « tâche Airflow en échec » reçue par l'équipe données")
    assert mail[0]["Subject"].startswith("[TECHNIQUE · données]")

    again = api("POST", "/v1/reports/weekly-revenue/requests", tokens["admin"], json={"week_start": WEEK_ZERO.isoformat()})
    rid2 = read_json(again, 200, 202)["id"]
    done = wait_until(lambda: next((x for x in read_json(api("GET", "/v1/reports/weekly-revenue/requests?limit=50", tokens["admin"]))["items"] if x["id"] == rid2 and x["status"] in ("DONE", "FAILED")), None),
                      600, interval=10, what="même demande rejouée après rétablissement du droit")
    assert done["status"] == "DONE", done

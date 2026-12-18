"""Reprises du rapport hebdomadaire (chantier 2 et 4 de l'audit), sur la pile réelle et un jeu ISOLÉ (table Delta de test, semaine 2025-W10 sans donnée réelle) :

  * arrêt INJECTÉ après le commit PostgreSQL, puis après la table hebdomadaire : chaque relance termine les cibles Delta manquantes, MÊME SANS changement de chiffres, sans jamais doubler une ligne ;
  * le DagRun ÉCHOUE quand une tâche qui invalide le rapport échoue (avant la correction, la seule feuille « réussie » (close_request, all_done) le déclarait réussi) ;
  * une demande de relance abandonnée en RUNNING (bail échu, aucun DagRun) est reprise : elle va jusqu'à son DagRun déterministe `request__<id>` et n'y reste pas bloquée.
PostgreSQL + S3 ne sont pas une transaction : le test montre l'état par cible et la reprise, pas une atomicité."""
import json
import subprocess
import time
from datetime import date, datetime, timedelta, timezone

import httpx
import pytest
from deltalake import DeltaTable

from conftest import analytics, pg_superuser, wait_until
from test_weekly_report import SCHEDULER, reporting_stack, tokens  # noqa: F401  (fixtures du module de référence)
from test_weekly_report_incidents import OLD_WEEK, PACKAGES, clean_db, sandbox, spark_job  # noqa: F401

AIRFLOW = "http://127.0.0.1:18085/api/v1"
FUTURE_MONDAY = date(2099, 1, 5)                      # semaine non terminée : la période est refusée, donc une tâche échoue réellement


def raw_job(env: dict[str, str], run_id: str) -> subprocess.CompletedProcess:
    cmd = ["docker", "exec", *[a for k, v in env.items() for a in ("-e", f"{k}={v}")], SCHEDULER, "spark-submit", "--master", "local[2]", "--driver-memory", "1g", "--conf", "spark.jars.ivy=/opt/ivy",
           "--packages", PACKAGES, "/opt/airflow/dags/reloop_reporting/weekly_revenue_job.py", "--week-start", OLD_WEEK.isoformat(), "--run-id", run_id, "--trigger", "MANUAL"]
    return subprocess.run(cmd, capture_output=True, text=True, timeout=600, encoding="utf-8")


def rows_of(sandbox, table: str, report_id: int) -> int:
    try:
        t = DeltaTable(f"s3://consumption/{sandbox['base']}/{table}", storage_options=sandbox["opts"]).to_pyarrow_table(columns=["report_id"]).to_pylist()
    except Exception:  # noqa: BLE001 : table pas encore créée = aucune ligne
        return 0
    return sum(1 for r in t if r["report_id"] == report_id)


def publications(report_id: int) -> dict[str, str]:
    return dict(analytics("SELECT target, status FROM weekly_report_publications WHERE report_id = %s", (report_id,)))


def test_a_crash_between_postgresql_and_the_delta_tables_is_repaired_by_a_relaunch_without_duplicates(sandbox, reporting_stack):
    crash = raw_job({**sandbox["env"], "REPORT_TEST_CRASH_AFTER": "postgres"}, "tst-crash-1")
    assert crash.returncode != 0 and "arrêt injecté après postgres" in crash.stdout + crash.stderr
    rid = analytics("SELECT id FROM weekly_revenue_reports WHERE week_start = %s AND status = 'CURRENT'", (OLD_WEEK,))[0][0]
    assert publications(rid) == {} and rows_of(sandbox, "weekly_revenue", rid) == 0, "PostgreSQL est commité, Delta n'a rien reçu : l'état intermédiaire existe vraiment"

    half = raw_job({**sandbox["env"], "REPORT_TEST_CRASH_AFTER": "weekly"}, "tst-crash-2")        # relance SANS changement de chiffres, arrêtée après la table hebdomadaire
    assert half.returncode != 0 and "arrêt injecté après weekly" in half.stdout + half.stderr
    assert publications(rid) == {"DELTA_WEEKLY": "DONE"} and rows_of(sandbox, "weekly_revenue", rid) == 1 and rows_of(sandbox, "weekly_revenue_daily", rid) == 0

    done = spark_job(sandbox["env"], "tst-crash-3")                                                  # relance finale : « UNCHANGED » termine la cible quotidienne oubliée
    assert done["outcome"] == "UNCHANGED"
    assert publications(rid) == {"DELTA_WEEKLY": "DONE", "DELTA_DAILY": "DONE"}
    assert rows_of(sandbox, "weekly_revenue", rid) == 1 and rows_of(sandbox, "weekly_revenue_daily", rid) == 7

    again = spark_job(sandbox["env"], "tst-crash-4")                                                 # rejeu : aucune ligne en double
    assert again["outcome"] == "UNCHANGED"
    assert rows_of(sandbox, "weekly_revenue", rid) == 1 and rows_of(sandbox, "weekly_revenue_daily", rid) == 7


def _dag_run(dag: str, run_id: str) -> dict:
    return httpx.get(f"{AIRFLOW}/dags/{dag}/dagRuns/{run_id}", timeout=20).json()


def _delete_run(dag: str, run_id: str) -> None:
    httpx.delete(f"{AIRFLOW}/dags/{dag}/dagRuns/{run_id}", timeout=20)            # nettoyage de MES exécutions de test seulement


def test_the_dag_run_fails_when_a_task_that_invalidates_the_report_fails(reporting_stack):
    run_id = f"tst-verdict-{int(time.time())}"
    dag = "reloop_weekly_revenue_report"
    try:
        r = httpx.post(f"{AIRFLOW}/dags/{dag}/dagRuns", json={"dag_run_id": run_id, "conf": {"week_start": FUTURE_MONDAY.isoformat()}}, timeout=30)
        assert r.status_code == 200, r.text
        wait_until(lambda: _dag_run(dag, run_id)["state"] in ("failed", "success"), 480, interval=10, what="fin du DagRun (échec de la période refusée, reprise automatique comprise)")
        assert _dag_run(dag, run_id)["state"] == "failed", "la clôture a réussi mais le rapport est invalidé : le DagRun doit échouer"
        states = {t["task_id"]: t["state"] for t in httpx.get(f"{AIRFLOW}/dags/{dag}/dagRuns/{run_id}/taskInstances", timeout=20).json()["task_instances"]}
        assert states["resolve_period"] == "failed" and states["close_request"] == "success" and states["verdict"] == "failed", states
    finally:
        _delete_run(dag, run_id)


def test_an_abandoned_running_request_is_taken_over_and_reaches_its_deterministic_dag_run(reporting_stack):
    dag = "reloop_weekly_revenue_report"
    with pg_superuser() as c:
        c.execute("SET search_path = analytics")
        c.execute("DELETE FROM weekly_report_requests WHERE week_start = %s", (FUTURE_MONDAY + timedelta(days=7),))
        rid = c.execute("INSERT INTO weekly_report_requests (week_start, requested_by, status, lease_until) VALUES (%s, 'test-reprise', 'RUNNING', now() - interval '5 minutes') RETURNING id",
                        (FUTURE_MONDAY + timedelta(days=7),)).fetchone()[0]
        c.commit()
    run_id = f"request__{rid}"
    try:
        def state():
            return analytics("SELECT status, dag_run_id FROM weekly_report_requests WHERE id = %s", (rid,))[0]
        wait_until(lambda: state()[0] != "RUNNING" or state()[1] == run_id, 240, interval=10, what="la demande abandonnée est reprise (remise en attente puis déclenchée)")
        wait_until(lambda: state()[0] in ("FAILED", "DONE"), 480, interval=10, what="la demande est clôturée avec son vrai résultat")
        assert state() == ("FAILED", run_id), "période future refusée : la demande se termine en échec, rattachée à son DagRun déterministe, et n'est pas restée RUNNING"
    finally:
        _delete_run(dag, run_id)
        with pg_superuser() as c:
            c.execute("DELETE FROM analytics.weekly_report_requests WHERE id = %s", (rid,))
            c.commit()

"""DAG « reloop_weekly_revenue_report » : rapport hebdomadaire du chiffre d'affaires (ADR-035).

    résoudre la période ─► calcul Spark ─► contrôles ─► exports (PDF, CSV, XLSX relus) ─► notification ─► clôture de la demande éventuelle

Planification : le LUNDI à 08:00 heure de Paris, pour la semaine civile TERMINÉE (lundi 00:00 inclus au lundi suivant 00:00 exclu). Le déclenchement (08:00) et la période analysée sont
deux choses distinctes : la période est recalculée par `reloop_reporting.periods` à partir de l'instant de déclenchement, JAMAIS de l'intervalle de données d'Airflow
(qui irait de lundi 08:00 à lundi 08:00). Une relance manuelle peut viser n'importe quelle semaine terminée (paramètre `week_start`).

Idempotence : une relance de la même semaine ne crée aucun doublon ; si les chiffres sont identiques rien n'est publié ni envoyé (UNCHANGED) ; s'ils diffèrent, une révision numérotée
est créée et notifiée explicitement. Le calcul est un vrai job Spark ; aucun total ne vient d'un modèle de langage.
"""
from __future__ import annotations

import json
import os
import subprocess
from datetime import timedelta

import pendulum
from airflow.decorators import dag, task
from airflow.exceptions import AirflowFailException
from airflow.operators.python import get_current_context

from reloop_reporting import exports, notify, periods, store

JOB = "/opt/airflow/dags/reloop_reporting/weekly_revenue_job.py"
PACKAGES = os.environ.get("SPARK_PACKAGES", "io.delta:delta-spark_2.13:4.0.1,org.apache.hadoop:hadoop-aws:3.4.1")


@dag(dag_id="reloop_weekly_revenue_report", schedule="0 8 * * 1", start_date=pendulum.datetime(2026, 12, 1, tz=periods.TZ_NAME), catchup=False, max_active_runs=1,
     default_args={"retries": 1, "retry_delay": timedelta(minutes=2)}, tags=["reloop", "reporting", "spark"], doc_md=__doc__,
     params={"week_start": "", "requested_by": "", "request_id": 0})
def reloop_weekly_revenue_report():

    @task
    def resolve_period() -> dict:
        ctx = get_current_context()
        run = ctx["dag_run"]
        conf = {**(ctx["params"] or {}), **(run.conf or {})}
        # Planifié : l'instant de déclenchement est la FIN de l'intervalle (lundi 08:00). Manuel : Airflow rattache l'exécution au dernier créneau planifié ; l'instant qui compte est
        # alors celui de la demande (date logique = maintenant), sinon une relance le lundi à 07:00 verrait encore la semaine d'avant.
        trigger = (run.data_interval_end if run.run_type == "scheduled" else run.logical_date) or pendulum.now("UTC")
        period = periods.resolve_period(trigger, (conf.get("week_start") or None), now=pendulum.now("UTC"))
        return {"week_start": period.week_start.isoformat(), "label": period.label, "hours": period.hours, "run_id": run.run_id,
                "trigger_kind": "SCHEDULED" if run.run_type == "scheduled" else "MANUAL", "requested_by": conf.get("requested_by") or None,
                "request_id": int(conf.get("request_id") or 0), "triggered_at": str(trigger)}

    @task(execution_timeout=timedelta(minutes=20))
    def compute(p: dict) -> dict:
        cmd = ["spark-submit", "--master", "local[2]", "--driver-memory", "1g", "--conf", "spark.jars.ivy=/opt/ivy", "--packages", PACKAGES, JOB, "--week-start", p["week_start"],
               "--run-id", p["run_id"], "--trigger", p["trigger_kind"]] + (["--requested-by", p["requested_by"]] if p["requested_by"] else [])
        out = subprocess.run(cmd, capture_output=True, text=True)
        line = next((ln for ln in out.stdout.splitlines() if ln.startswith("RAPPORT ")), None)
        if out.returncode != 0 or not line:
            raise AirflowFailException(f"le calcul Spark a échoué (code {out.returncode}) : {out.stderr[-1200:]}")
        return json.loads(line[len("RAPPORT "):])

    @task
    def controls(result: dict) -> dict:
        conn = store.connect()
        try:
            r = store.load_report(conn, result["report_id"])
            problems = []
            if r["net_cash_cents"] != r["gross_paid_cents"] - r["refunds_cents"]:
                problems.append("net != brut - remboursements")
            daily = r["detail"]["daily"]
            if len(daily) != 7:
                problems.append(f"{len(daily)} jours au lieu de 7")
            if sum(d["gross_cents"] for d in daily) != r["gross_paid_cents"]:
                problems.append("la somme des jours diffère du CA brut")
            if sum(d["refund_cents"] for d in daily) != r["refunds_cents"]:
                problems.append("la somme des jours diffère des remboursements")
            if r["period_end"] - r["period_start"] not in (timedelta(hours=167), timedelta(hours=168), timedelta(hours=169)):
                problems.append("durée de la période hors 167/168/169 heures")
            if r["paid_orders"] and r["avg_basket_cents"] is None:
                problems.append("panier moyen absent alors que des commandes sont payées")
            if not r["paid_orders"] and r["avg_basket_cents"] is not None:
                problems.append("panier moyen défini sans commande payée")
            if problems:
                raise AirflowFailException("contrôles échoués : " + " ; ".join(problems))
            return {**result, "controls": "ok"}
        finally:
            conn.close()

    @task
    def make_exports(result: dict) -> dict:
        conn = store.connect()
        try:
            report = store.load_report(conn, result["report_id"])
            have = store.stored_formats(conn, result["report_id"])
            if result["outcome"] == "UNCHANGED" and have == {"pdf", "csv", "xlsx"}:
                return {**result, "exports": "déjà présents"}
            files = exports.build_all(report)
            _verify(files, report)
            store.save_files(conn, result["report_id"], files)
            return {**result, "exports": sorted(files)}
        finally:
            conn.close()

    @task
    def send_notification(result: dict) -> dict:
        """La décision d'envoyer vient de la BASE (qui a déjà reçu quoi), jamais de la valeur transmise par les tâches précédentes : une reprise après incident ne peut ni faire
        sauter la notification d'une nouvelle révision ni la renvoyer. Une relance sans changement ne produit aucun e-mail (chaque destinataire a déjà SENT pour cette révision)."""
        conn = store.connect()
        try:
            report = store.load_report(conn, result["report_id"])
            kind = "REVISION" if report["supersedes_id"] else "NEW"
            return {**result, "notification": notify.notify(conn, result["report_id"], report, kind, report.get("change_summary"))}
        finally:
            conn.close()

    @task(trigger_rule="all_done")
    def close_request() -> None:
        """Clôture la demande de relance qui a déclenché cette exécution (le cas échéant) avec son résultat RÉEL, même si une tâche précédente a échoué (la période refusée par exemple)."""
        ctx = get_current_context()
        run = ctx["dag_run"]
        request_id = int((run.conf or {}).get("request_id") or 0)
        if not request_id:
            return
        tis = {ti.task_id: ti for ti in run.get_task_instances()}
        failed = sorted(t for t, ti in tis.items() if t != "close_request" and ti.state in ("failed", "upstream_failed"))
        conn = store.connect()
        try:
            if failed:
                store.finish_request(conn, request_id, status="FAILED", outcome="échec : " + ", ".join(failed), dag_run_id=run.run_id)
                return
            result = ctx["ti"].xcom_pull(task_ids="compute") or {}
            store.finish_request(conn, request_id, status="DONE", outcome=result.get("outcome", "?"), report_id=result.get("report_id"), dag_run_id=run.run_id)
        finally:
            conn.close()

    period = resolve_period()
    result = compute(period)
    checked = controls(result)
    exported = make_exports(checked)
    notified = send_notification(exported)
    notified >> close_request()


def _verify(files: dict, report: dict) -> None:
    """Relit chaque export produit : un fichier illisible ou sans les bons montants fait échouer la tâche AVANT sa publication."""
    import csv
    import io

    pdf_name, _m, pdf, _d = files["pdf"]
    from pypdf import PdfReader
    text = "\n".join(page.extract_text() or "" for page in PdfReader(io.BytesIO(pdf)).pages)
    for needle in (report["week_label"], exports.euros(report["gross_paid_cents"]), exports.euros(report["net_cash_cents"])):
        if needle not in text:
            raise AirflowFailException(f"PDF {pdf_name} : « {needle} » introuvable après relecture")
    from openpyxl import load_workbook
    wb = load_workbook(io.BytesIO(files["xlsx"][2]), read_only=True)
    if "Résumé" not in wb.sheetnames:
        raise AirflowFailException("XLSX sans feuille Résumé")
    rows = list(csv.DictReader(io.StringIO(files["csv"][2].decode("utf-8"))))
    gross = next((r["valeur"] for r in rows if r["cle"] == "gross_paid_cents"), None)
    if gross != str(report["gross_paid_cents"]):
        raise AirflowFailException("CSV : CA brut différent du rapport")


reloop_weekly_revenue_report()

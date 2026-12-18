"""DAG « reloop_weekly_revenue_requests » : relève les demandes de relance AUTORISÉES enregistrées par l'API (table weekly_report_requests) et lance le rapport correspondant.

L'application n'a aucun accès à Airflow (son interface est locale et sans authentification) : l'autorisation (rôle administrateur) est contrôlée par l'API, la demande est enregistrée,
puis ce DAG, toutes les minutes, la transmet. Une seule demande en cours par semaine (index unique en base) : une double demande ne lance qu'un calcul.
"""
from __future__ import annotations

from datetime import timedelta

import pendulum
from airflow.api.common.trigger_dag import trigger_dag
from airflow.exceptions import DagRunAlreadyExists
from airflow.decorators import dag, task
from airflow.exceptions import AirflowSkipException

from reloop_reporting import periods, store, reliability


@dag(dag_id="reloop_weekly_revenue_requests", schedule="* * * * *", start_date=pendulum.datetime(2026, 12, 1, tz=periods.TZ_NAME), catchup=False, max_active_runs=1,
     default_args={"retries": 0, "execution_timeout": timedelta(seconds=50)}, tags=["reloop", "reporting"], doc_md=__doc__)
def reloop_weekly_revenue_requests():

    @task
    def reconcile() -> dict:
        """Reprend les demandes RUNNING dont le bail est échu : arrêt AVANT le déclenchement (remise en attente, même run_id ensuite), APRÈS (rattachement au DagRun existant, jamais un second),
        ou DagRun terminé sans clôture de la demande."""
        from airflow.models import DagRun
        conn = store.connect()
        done = []
        try:
            for r in store.running_requests(conn):
                run_id = f"request__{r['id']}"
                runs = DagRun.find(dag_id="reloop_weekly_revenue_report", run_id=run_id)
                state = str(runs[0].state) if runs else None
                action = reliability.request_action(r["lease_until"], state, reliability.now_utc())
                if action == "REQUEUE":
                    store.requeue_request(conn, r["id"])
                elif action == "ATTACH":
                    store.extend_lease(conn, r["id"], run_id)
                elif action in ("FINISH_OK", "FINISH_FAILED"):
                    ok = action == "FINISH_OK"
                    store.finish_request(conn, r["id"], status="DONE" if ok else "FAILED", outcome="repris : DagRun terminé" if ok else "échec : DagRun terminé en erreur",
                                         report_id=store.current_report_id(conn, r["week_start"]) if ok else None, dag_run_id=run_id)
                done.append({"request_id": r["id"], "action": action})
        finally:
            conn.close()
        return {"reconciled": done}

    @task
    def forward() -> dict:
        conn = store.connect()
        try:
            request = store.next_pending_request(conn)
            if request is None:
                raise AirflowSkipException("aucune demande en attente")
            run_id = f"request__{request['id']}"
            try:
                trigger_dag(dag_id="reloop_weekly_revenue_report", run_id=run_id,
                            conf={"week_start": request["week_start"].isoformat(), "requested_by": request["requested_by"], "request_id": request["id"]}, replace_microseconds=False)
            except DagRunAlreadyExists:                      # arrêt après un déclenchement précédent : le DagRun existe, on s'y rattache
                store.extend_lease(conn, request["id"], run_id)
            except Exception as e:  # noqa: BLE001 : l'échec du lancement est enregistré, jamais perdu
                store.finish_request(conn, request["id"], status="FAILED", outcome=f"lancement impossible : {type(e).__name__}", dag_run_id=run_id)
                raise
            return {"request_id": request["id"], "run_id": run_id}
        finally:
            conn.close()

    reconcile() >> forward()


reloop_weekly_revenue_requests()

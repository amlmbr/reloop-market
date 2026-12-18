"""Fiabilité des rapports : reprise d'une demande, e-mail à l'issue inconnue, cibles de publication, issue du DagRun (sans Airflow ni base)."""
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "dags"))
from reloop_reporting import reliability as R  # noqa: E402

NOW = datetime(2026, 12, 18, 3, 0, tzinfo=timezone.utc)
LATER, EARLIER = NOW + timedelta(minutes=2), NOW - timedelta(minutes=2)


def test_a_request_with_a_valid_lease_is_left_alone():
    assert R.request_action(LATER, None, NOW) == "WAIT"


def test_a_request_stopped_before_the_trigger_is_requeued_and_after_it_is_attached_not_duplicated():
    assert R.request_action(EARLIER, None, NOW) == "REQUEUE"
    assert R.request_action(EARLIER, "running", NOW) == "ATTACH" and R.request_action(None, "queued", NOW) == "ATTACH"


def test_a_finished_dag_run_closes_a_request_that_was_never_closed():
    assert R.request_action(EARLIER, "success", NOW) == "FINISH_OK"
    assert R.request_action(EARLIER, "failed", NOW) == "FINISH_FAILED"


def test_the_message_id_is_stable_and_differs_per_report_and_recipient():
    assert R.message_id(7, "a@x.invalid") == R.message_id(7, " A@X.invalid ")
    assert R.message_id(7, "a@x.invalid") != R.message_id(8, "a@x.invalid") != R.message_id(8, "b@x.invalid")
    assert re.fullmatch(r"<report-7-[0-9a-f]{20}@reloop\.invalid>", R.message_id(7, "a@x.invalid"))


def test_send_decisions_cover_every_state():
    assert R.send_decision(None, NOW) == "NEW"
    assert R.send_decision({"status": "SENT"}, NOW) == "SKIP"
    assert R.send_decision({"status": "SENDING", "lease_until": LATER}, NOW) == "BUSY"
    assert R.send_decision({"status": "SENDING", "lease_until": EARLIER}, NOW) == "RESEND_UNCERTAIN", "arrêt entre l'envoi et son enregistrement"
    assert R.send_decision({"status": "UNCERTAIN"}, NOW) == "RESEND_UNCERTAIN"
    assert R.send_decision({"status": "FAILED"}, NOW) == "RETRY" and R.send_decision({"status": "NOT_CONFIGURED"}, NOW) == "RETRY"


def test_a_relaunch_without_changes_still_repairs_the_missing_delta_targets():
    assert R.targets_to_publish({}) == ["DELTA_WEEKLY", "DELTA_DAILY"]
    assert R.targets_to_publish({"DELTA_WEEKLY": "DONE"}) == ["DELTA_DAILY"], "arrêt après la table hebdomadaire et avant la quotidienne"
    assert R.targets_to_publish({"DELTA_WEEKLY": "DONE", "DELTA_DAILY": "DONE"}) == []
    assert R.targets_to_publish({"DELTA_WEEKLY": "FAILED", "DELTA_DAILY": "DONE"}) == ["DELTA_WEEKLY"]


def test_the_dag_run_fails_when_an_invalidating_task_failed_even_if_the_closing_task_succeeded():
    ok = {"resolve_period": "success", "compute": "success", "controls": "success", "make_exports": "success", "send_notification": "success", "close_request": "success"}
    assert R.invalidating_failures(ok) == []
    for task in ("compute", "controls", "make_exports", "send_notification"):
        bad = dict(ok, **{task: "failed"})
        assert R.invalidating_failures(bad) == [task], task
    assert R.invalidating_failures(dict(ok, compute="failed", controls="upstream_failed")) == ["compute", "controls"]


def test_the_dag_source_ends_with_a_verdict_leaf_that_propagates_the_failure():
    """Preuve statique (la preuve d'exécution est dans tests/integration/data) : la dernière feuille est `verdict` et elle s'exécute après la clôture même en cas d'échec."""
    src = (HERE.parent / "dags" / "weekly_revenue_report.py").read_text(encoding="utf-8")
    assert "def verdict" in src and re.search(r"close_request\(\)\s*>>\s*verdict\(\)", src) or "closed >> verdict" in src
    assert 'trigger_rule="all_done"' in src and "AirflowFailException" in src[src.index("def verdict"):]


# --- lecture de la quarantaine : une table absente n'est pas une erreur de lecture ---------------------------------------------------
def test_a_missing_quarantine_table_means_no_quarantine():
    assert R.is_missing_table(Exception("[DELTA_PATH_DOES_NOT_EXIST] s3a://staging/quarantine doesn't exist"))
    assert R.is_missing_table(Exception("s3a://staging/quarantine is not a Delta table"))


def test_any_other_read_error_is_never_turned_into_zero_quarantined_events():
    for error in (PermissionError("403 AccessDenied"), TimeoutError("connection timed out"), ValueError("corrupt checkpoint")):
        assert not R.is_missing_table(error), error

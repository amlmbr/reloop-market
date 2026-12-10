"""La règle « semaine civile Europe/Paris » vit à deux endroits qui se déploient séparément (API et DAG) : elle doit donner les mêmes instants, sur plusieurs années et à chaque changement d'heure."""
import importlib.util
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from app.services import report_periods as api

DAG_MODULE = Path(__file__).resolve().parents[4] / "data" / "airflow" / "dags" / "reloop_reporting" / "periods.py"
spec = importlib.util.spec_from_file_location("dag_periods", DAG_MODULE)
dag = importlib.util.module_from_spec(spec)
sys.modules["dag_periods"] = dag          # nécessaire aux dataclasses du module chargé par chemin
spec.loader.exec_module(dag)


def test_the_api_and_the_dag_agree_on_every_week_of_four_years():
    monday = date(2024, 1, 1)
    for _ in range(4 * 53):
        assert api.week_end_utc(monday) == dag.period_for_week(monday).end_utc, monday
        assert api.monday_of(monday + timedelta(days=3)) == monday
        monday += timedelta(days=7)


def test_a_week_is_finished_only_after_its_end_instant():
    monday = date(2026, 12, 7)
    end = api.week_end_utc(monday)
    assert end == datetime(2026, 12, 13, 23, 0, tzinfo=timezone.utc)                   # lundi 14 décembre 00:00 Paris (UTC+1)
    assert not api.is_finished(monday, end - timedelta(seconds=1))
    assert api.is_finished(monday, end)


def test_clock_change_weeks_end_at_the_right_instant():
    assert api.week_end_utc(date(2026, 3, 23)) == datetime(2026, 3, 29, 22, 0, tzinfo=timezone.utc)    # 167 h : fin à 00:00 CEST
    assert api.week_end_utc(date(2026, 10, 19)) == datetime(2026, 10, 25, 23, 0, tzinfo=timezone.utc)  # 169 h : fin à 00:00 CET

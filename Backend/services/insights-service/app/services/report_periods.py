"""Semaine civile Europe/Paris côté API : la même règle que le DAG (Backend/data/airflow/dags/reloop_reporting/periods.py), recopiée parce que les deux unités se déploient séparément ;
tests/unit/test_report_periods.py vérifie qu'elles donnent exactement les mêmes instants sur plusieurs années, changements d'heure compris."""
from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Europe/Paris")


def monday_of(d: date) -> date:
    return d - timedelta(days=d.weekday())


def week_end_utc(week_start: date) -> datetime:
    """Fin (exclue) de la semaine civile commençant ce lundi : le lundi suivant à 00:00 heure de Paris, exprimé en UTC."""
    return datetime.combine(week_start + timedelta(days=7), time.min, tzinfo=TZ).astimezone(timezone.utc)


def is_finished(week_start: date, now: datetime | None = None) -> bool:
    return week_end_utc(week_start) <= (now or datetime.now(timezone.utc))

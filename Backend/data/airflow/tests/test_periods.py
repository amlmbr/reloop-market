"""Période du rapport hebdomadaire : semaine civile Europe/Paris, indépendante de l'heure de déclenchement et des changements d'heure."""
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "dags"))
from reloop_reporting import periods as P  # noqa: E402

PARIS = ZoneInfo("Europe/Paris")


def paris(y, m, d, hh=0, mm=0):
    return datetime(y, m, d, hh, mm, tzinfo=PARIS)


def test_a_monday_0800_trigger_analyses_the_week_that_just_ended():
    p = P.last_completed_week(paris(2026, 12, 14, 8, 0))
    assert p.week_start == date(2026, 12, 7) and p.label == "2026-W50" and p.hours == 168
    assert p.start_utc == datetime(2026, 12, 6, 23, 0, tzinfo=timezone.utc)      # lundi 00:00 Paris = dimanche 23:00 UTC (hiver)
    assert p.end_utc == datetime(2026, 12, 13, 23, 0, tzinfo=timezone.utc)


def test_the_airflow_interval_is_not_the_analysed_period():
    """Airflow rattache la planification « lundi 08:00 » à [lundi 08:00, lundi 08:00] : prendre cet intervalle comme période serait faux d'une demi-journée."""
    interval_start, interval_end = paris(2026, 12, 7, 8, 0), paris(2026, 12, 14, 8, 0)
    wrong = (interval_start.astimezone(timezone.utc), interval_end.astimezone(timezone.utc))
    p = P.last_completed_week(interval_end)
    assert (p.start_utc, p.end_utc) != wrong
    assert p.start_utc < wrong[0] and p.end_utc < wrong[1]


@pytest.mark.parametrize("trigger,expected_monday", [
    (paris(2026, 12, 14, 0, 0), date(2026, 12, 7)),        # lundi 00:00 pile : la semaine précédente est déjà close (fin exclue)
    (paris(2026, 12, 13, 23, 59), date(2026, 11, 30)),     # dimanche 23:59 : la semaine du 7 n'est PAS terminée
    (paris(2026, 12, 16, 15, 30), date(2026, 12, 7)),      # mercredi : relance tardive de la même semaine
    (datetime(2026, 12, 14, 7, 0, tzinfo=timezone.utc), date(2026, 12, 7)),   # même instant que lundi 08:00 Paris, exprimé en UTC
])
def test_the_last_completed_week_depends_only_on_the_instant(trigger, expected_monday):
    assert P.last_completed_week(trigger).week_start == expected_monday


def test_the_spring_clock_change_makes_a_167_hour_week():
    p = P.period_for_week(date(2026, 3, 23))
    assert p.hours == 167
    assert p.start_utc == datetime(2026, 3, 22, 23, 0, tzinfo=timezone.utc)      # CET (UTC+1)
    assert p.end_utc == datetime(2026, 3, 29, 22, 0, tzinfo=timezone.utc)        # CEST (UTC+2) : lundi 30 mars 00:00
    assert P.last_completed_week(paris(2026, 3, 30, 8, 0)).week_start == date(2026, 3, 23)


def test_the_autumn_clock_change_makes_a_169_hour_week():
    p = P.period_for_week(date(2026, 10, 19))
    assert p.hours == 169
    assert p.start_utc == datetime(2026, 10, 18, 22, 0, tzinfo=timezone.utc)     # CEST
    assert p.end_utc == datetime(2026, 10, 25, 23, 0, tzinfo=timezone.utc)       # CET


def test_consecutive_weeks_leave_no_gap_and_no_overlap():
    d = date(2026, 1, 5)
    previous_end = P.period_for_week(d).end_utc
    for _ in range(60):
        d = date.fromordinal(d.toordinal() + 7)
        p = P.period_for_week(d)
        assert p.start_utc == previous_end
        previous_end = p.end_utc


def test_a_week_has_seven_local_days_starting_on_monday():
    days = P.period_for_week(date(2026, 12, 7)).local_days()
    assert days[0] == date(2026, 12, 7) and days[-1] == date(2026, 12, 13) and len(days) == 7


def test_a_naive_instant_and_a_non_monday_are_refused():
    with pytest.raises(ValueError, match="fuseau"):
        P.last_completed_week(datetime(2026, 12, 14, 8, 0))
    with pytest.raises(ValueError, match="lundi"):
        P.period_for_week(date(2026, 12, 8))


def test_a_manual_run_can_name_any_day_of_a_finished_week():
    now = paris(2026, 12, 15, 10, 0)
    assert P.resolve_period(now, "2026-12-10", now=now).week_start == date(2026, 12, 7)
    assert P.resolve_period(now, "2026-12-07", now=now).label == "2026-W50"


def test_a_week_still_in_progress_is_refused():
    now = paris(2026, 12, 10, 10, 0)
    with pytest.raises(ValueError, match="pas terminée"):
        P.resolve_period(now, "2026-12-08", now=now)


def test_without_a_requested_week_the_period_is_the_last_completed_one():
    now = paris(2026, 12, 14, 8, 0)
    assert P.resolve_period(now).week_start == date(2026, 12, 7)


def test_the_iso_label_follows_the_iso_year_around_new_year():
    assert P.period_for_week(date(2025, 12, 29)).label == "2026-W01"

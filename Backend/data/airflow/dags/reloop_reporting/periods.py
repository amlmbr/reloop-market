"""Période analysée d'un rapport hebdomadaire : la SEMAINE CIVILE Europe/Paris, du lundi 00:00 inclus au lundi suivant 00:00 exclu.

Deux instants à ne jamais confondre :
  * l'instant de DÉCLENCHEMENT (ici : lundi 08:00 Paris, planification Airflow) ;
  * la PÉRIODE ANALYSÉE (la semaine civile terminée juste avant).
Airflow 2.10 rattache une exécution planifiée à l'intervalle [déclenchement précédent, déclenchement) : pour « lundi 08:00 », cet intervalle va de lundi 08:00 à lundi 08:00,
ce qui n'est PAS une semaine civile. La période est donc recalculée ici à partir de l'instant de déclenchement et du calendrier Europe/Paris, jamais de l'intervalle d'Airflow.

Les changements d'heure tombent toujours un dimanche : une semaine dure 167 h (fin mars), 168 h, ou 169 h (fin octobre) ; le lundi 00:00 est sans ambiguïté.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

TZ_NAME = "Europe/Paris"
TZ = ZoneInfo(TZ_NAME)


@dataclass(frozen=True)
class ReportPeriod:
    week_start: date          # lundi, date LOCALE Europe/Paris
    start_utc: datetime       # instant inclus
    end_utc: datetime         # instant exclu
    label: str                # semaine ISO, par exemple 2026-W50
    hours: int                # durée réelle : 167, 168 ou 169

    def local_days(self) -> list[date]:
        """Les sept dates locales de la semaine (pour les agrégats quotidiens, jamais en UTC)."""
        return [self.week_start + timedelta(days=i) for i in range(7)]


def monday_of(d: date) -> date:
    return d - timedelta(days=d.weekday())


def _local_midnight_utc(d: date) -> datetime:
    local = datetime.combine(d, time.min, tzinfo=TZ)
    if local.replace(fold=1).utcoffset() != local.replace(fold=0).utcoffset():
        raise ValueError(f"minuit local ambigu ou inexistant le {d} : une semaine commence toujours un lundi, jour sans changement d'heure")
    return local.astimezone(timezone.utc)


def period_for_week(week_start: date) -> ReportPeriod:
    if week_start.weekday() != 0:
        raise ValueError(f"{week_start} n'est pas un lundi : une semaine civile commence le lundi")
    start = _local_midnight_utc(week_start)
    end = _local_midnight_utc(week_start + timedelta(days=7))
    iso = week_start.isocalendar()
    return ReportPeriod(week_start, start, end, f"{iso.year}-W{iso.week:02d}", int((end - start).total_seconds() // 3600))


def last_completed_week(trigger: datetime) -> ReportPeriod:
    """La dernière semaine civile TERMINÉE à l'instant `trigger` (un instant avec fuseau obligatoire). Un déclenchement le lundi à 00:00 pile voit déjà la semaine précédente close."""
    if trigger.tzinfo is None:
        raise ValueError("l'instant de déclenchement doit porter un fuseau horaire")
    local = trigger.astimezone(TZ)
    return period_for_week(monday_of(local.date()) - timedelta(days=7))


def resolve_period(trigger: datetime, requested_week: str | None = None, *, now: datetime | None = None) -> ReportPeriod:
    """Période d'une exécution : la semaine demandée (relance manuelle, date de son lundi ou n'importe quel jour de la semaine) ou, à défaut, la dernière semaine terminée.
    Une semaine non terminée est refusée : un rapport sur une période en cours serait un montant provisoire présenté comme définitif."""
    if requested_week:
        period = period_for_week(monday_of(date.fromisoformat(requested_week)))
        reference = now or trigger
        if period.end_utc > reference.astimezone(timezone.utc):
            raise ValueError(f"la semaine {period.label} n'est pas terminée (fin le {period.end_utc.astimezone(TZ):%Y-%m-%d %H:%M} heure de Paris)")
        return period
    return last_completed_week(trigger)

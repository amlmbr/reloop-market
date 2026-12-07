"""Automatisations : rapports journalier et hebdomadaire planifiés, plan de réapprovisionnement déclenché par un stock sous seuil.

Garanties portées par le code :
- UNE exécution par fenêtre (`automation_runs`, clé unique automation + fenêtre) : un redémarrage, deux réplicas ou un tick répété ne produisent jamais deux rapports pour la même fenêtre ;
- les fenêtres sont des JOURS CIVILS Europe/Paris complets (le rapport hebdomadaire couvre exactement la semaine ISO précédente, même en rattrapage) ;
- un événement « stock sous seuil » produit un plan de réapprovisionnement PROPOSÉ (rapport + brouillons d'actions) : jamais une quantité physique ;
- la lecture des API métier se fait avec l'IDENTITÉ DE SERVICE configurée (client Keycloak dédié) ou, pour un déclenchement manuel, avec les droits de l'administrateur qui le demande ;
  sans identité de service configurée, l'ordonnanceur reste NOT_CONFIGURED : rien ne tourne en silence sous une autre identité ;
- une source indisponible rend la section « indisponible » (jamais zéro) ; une exécution incomplète est marquée `partial`, rejouable avec un délai et un nombre d'essais bornés ;
- la GÉNÉRATION d'un rapport est séparée de son ENVOI : cette version ne l'envoie à personne (aucun e-mail, aucun webhook).
"""
from __future__ import annotations

import asyncio
import hashlib
import logging
import time
from datetime import date, datetime, time as dtime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

import httpx

from ..core import metrics as M
from ..exceptions import ToolError
from . import report_service

PARIS = ZoneInfo("Europe/Paris")
OWNER = "system:automation"
NAMES = ("daily_report", "weekly_report", "low_stock_replenishment")
DEFINITIONS = {
    "daily_report": "Rapport journalier de la veille civile (Europe/Paris), généré chaque jour après l'heure configurée",
    "weekly_report": "Rapport hebdomadaire de la semaine ISO précédente, généré le lundi après l'heure configurée (rattrapage possible jusqu'au lundi suivant)",
    "low_stock_replenishment": "Plan de réapprovisionnement PROPOSÉ quand des références passent sous leur seuil : une exécution par jour et par ensemble de références concernées",
}
log = logging.getLogger("reloop.assistant.automation")


class ServiceIdentity:
    """Jeton de l'identité de service (client_credentials Keycloak), mis en cache jusqu'à son expiration. NOT_CONFIGURED tant que le client n'est pas renseigné."""

    def __init__(self, settings: Any, client: httpx.AsyncClient | None = None):
        self.s, self._client = settings, client
        self._tok: tuple[str, float] | None = None
        self.last_error: str | None = None

    @property
    def configured(self) -> bool:
        return bool(self.s.automation_client_id and self.s.automation_client_secret)

    def state(self) -> dict[str, Any]:
        if not self.configured:
            return {"state": "NOT_CONFIGURED", "detail": "aucun client de service renseigné (ASSISTANT_AUTOMATION_CLIENT_ID / _SECRET) : l'ordonnanceur ne démarre pas"}
        return {"state": "UNAVAILABLE" if self.last_error else "READY" if self._tok else "CONFIGURED_UNTESTED", "client_id": self.s.automation_client_id, "detail": self.last_error}

    async def token(self) -> str:
        if self._tok and self._tok[1] - 30 > time.monotonic():
            return self._tok[0]
        c = self._client or httpx.AsyncClient()
        try:
            r = await c.post(self.s.automation_token_url, data={"grant_type": "client_credentials", "client_id": self.s.automation_client_id, "client_secret": self.s.automation_client_secret}, timeout=15)
        except httpx.HTTPError as e:
            self.last_error = f"Keycloak injoignable ({type(e).__name__})"
            raise ToolError(self.last_error) from e
        finally:
            if self._client is None:
                await c.aclose()
        if r.status_code != 200:
            self.last_error = f"jeton refusé ({r.status_code})"
            raise ToolError(self.last_error)
        body = r.json()
        self.last_error = None
        self._tok = (body["access_token"], time.monotonic() + int(body.get("expires_in", 60)))
        return self._tok[0]


def _noon(d: date) -> datetime:
    return datetime.combine(d, dtime(12, 0), tzinfo=PARIS)


def due_windows(now: datetime, hour: int = 6) -> list[dict[str, Any]]:
    """Dernière fenêtre ÉCHUE de chaque rapport planifié : journalier = la veille (échu à `hour` h), hebdomadaire = la semaine ISO précédente (échu le lundi à `hour` h).
    `period_ref` ancre le calcul de période sur le bon jour : le rapport couvre exactement la fenêtre, même exécuté en rattrapage."""
    local = now.astimezone(PARIS)
    today = local.date()
    reported_day = today - timedelta(days=1) if local.hour >= hour else today - timedelta(days=2)
    monday = today - timedelta(days=today.weekday())
    week_start = monday - timedelta(days=7) if local.hour >= hour or today.weekday() > 0 else monday - timedelta(days=14)
    iso = week_start.isocalendar()
    return [{"automation": "daily_report", "window": reported_day.isoformat(), "kind": "daily", "period_ref": _noon(reported_day + timedelta(days=1))},
            {"automation": "weekly_report", "window": f"{iso.year}-W{iso.week:02d}", "kind": "weekly", "period_ref": _noon(week_start + timedelta(days=7))}]


async def run_report_window(repo: Any, gw: Any, token: str, w: dict[str, Any], now: datetime, initiator: str) -> dict[str, Any]:
    """Exécute UNE fenêtre planifiée si elle n'a pas déjà été traitée."""
    run = await repo.start_automation_run(w["automation"], w["window"], initiator)
    if run is None:
        M.DUPLICATES_PREVENTED.labels("automation_window").inc()
        M.AUTOMATION_RUNS.labels(w["automation"], "skipped").inc()
        return {"automation": w["automation"], "window": w["window"], "state": "skipped", "reason": "fenêtre déjà traitée (ou en cours)"}
    return await _execute(repo, run, w, lambda: report_service.generate_and_store(gw, repo, OWNER, token, w["kind"], None, trigger="schedule", now=now, period_ref=w["period_ref"], correlation_id=f"auto-{w['automation']}-{w['window']}"))


async def _execute(repo: Any, run: dict, w: dict, make: Any) -> dict[str, Any]:
    try:
        rep = await make()
        state = "done" if rep["complete"] else "partial"
        detail = {"report_id": rep["id"], "complete": rep["complete"], "unavailable": rep["unavailable"], "files_verified": [f["format"] for f in rep["files"] if f["verified"]]}
    except Exception as e:  # noqa: BLE001 : une exécution en échec est enregistrée, jamais perdue ni silencieuse
        state, detail = "failed", {"error": type(e).__name__, "message": str(e)[:200]}
        log.warning("automatisation %s fenêtre %s en échec : %s", w["automation"], w["window"], detail)
    await repo.finish_automation_run(run["id"], state, detail)
    M.AUTOMATION_RUNS.labels(w["automation"], state).inc()
    return {"automation": w["automation"], "window": w["window"], "state": state, **detail}


async def low_stock_event(repo: Any, gw: Any, token: str, now: datetime, initiator: str) -> dict[str, Any] | None:
    """Événement « références sous seuil » : None s'il n'y en a aucune. Fenêtre = jour + empreinte de l'ensemble concerné : même situation, même exécution ; situation différente, nouveau plan."""
    data = await gw.request("GET", "/v1/inventory", token, params={"low_only": "true", "page_size": 100})
    items = [l for l in data.get("items", []) if isinstance(l.get("quantity_available"), int) and isinstance(l.get("reorder_threshold"), int) and l["quantity_available"] <= l["reorder_threshold"]]
    if not items:
        return None
    sig = hashlib.sha256("|".join(sorted(f"{l['product_id']}:{l['warehouse_id']}:{l['quantity_available']}:{l['reorder_threshold']}" for l in items)).encode()).hexdigest()[:10]
    window = f"{now.astimezone(PARIS).date().isoformat()}:{sig}"
    w = {"automation": "low_stock_replenishment", "window": window}
    run = await repo.start_automation_run(w["automation"], window, initiator)
    if run is None:
        M.DUPLICATES_PREVENTED.labels("automation_window").inc()
        M.AUTOMATION_RUNS.labels(w["automation"], "skipped").inc()
        return {**w, "state": "skipped", "reason": "même situation déjà traitée aujourd'hui"}
    return await _execute(repo, run, w, lambda: report_service.generate_and_store(gw, repo, OWNER, token, "on_demand", "today", filters={"signature": sig}, sections=("low_stock",), trigger="event", now=now,
                                                                                   correlation_id=f"auto-lowstock-{window}"))


async def tick(repo: Any, gw: Any, token: str, now: datetime, hour: int = 6, initiator: str = "scheduler") -> list[dict[str, Any]]:
    out = [await run_report_window(repo, gw, token, w, now, initiator) for w in due_windows(now, hour)]
    try:
        ev = await low_stock_event(repo, gw, token, now, initiator)
        if ev:
            out.append(ev)
    except ToolError as e:
        out.append({"automation": "low_stock_replenishment", "state": "failed", "error": "ToolError", "message": str(e)[:200]})
    return out


async def scheduler(app: Any) -> None:
    """Boucle d'ordonnancement : ne démarre que si l'identité de service est configurée ; chaque tick est idempotent (une exécution par fenêtre)."""
    s, ident = app.state.settings, app.state.identity
    if not ident.configured:
        log.info("automatisations : NOT_CONFIGURED (aucune identité de service)")
        return
    while True:
        try:
            token = await ident.token()
            res = await tick(app.state.repo, app.state.agent.gateway, token, datetime.now(timezone.utc), s.automation_report_hour)
            if any(r["state"] != "skipped" for r in res):
                log.info("automatisations : %s", [(r["automation"], r["state"]) for r in res])
        except asyncio.CancelledError:
            raise
        except Exception as e:  # noqa: BLE001
            log.warning("tick d'automatisation en échec : %s", e)
        await asyncio.sleep(s.automation_tick_seconds)

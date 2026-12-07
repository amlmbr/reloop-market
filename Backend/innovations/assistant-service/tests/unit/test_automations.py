"""Automatisations : fenêtres civiles Europe/Paris, une exécution par fenêtre, rattrapage exact, reprise bornée après échec, événement stock sous seuil sans quantité physique, identité de service NOT_CONFIGURED."""
import asyncio
from datetime import datetime, timedelta, timezone

import httpx

from app.core.config import Settings
from app.exceptions import ToolError
from app.services import automations as A
from conftest import FakeGateway, MemoryRepo
from test_reporting import INVENTORY, ORDERS, REPAIRS


def run(c):
    return asyncio.run(c)


def paris(y, m, d, h, mi=0):
    return datetime(y, m, d, h, mi, tzinfo=A.PARIS).astimezone(timezone.utc)


def gw(**over):
    base = {"/v1/orders": {"items": ORDERS, "total": 6}, "/v1/repairs": {"items": REPAIRS, "total": 4}, "/v1/inventory": {"items": INVENTORY[:2], "total": 2}}
    base.update(over)
    return FakeGateway(base)


# ---------------------------------------------------------------------------------------------------------------------- fenêtres
def test_due_windows_are_the_latest_complete_civil_day_and_iso_week_in_paris():
    d = {w["automation"]: w for w in A.due_windows(paris(2026, 11, 24, 10))}                      # mardi 10 h
    assert d["daily_report"]["window"] == "2026-11-23" and d["weekly_report"]["window"] == "2026-W47"
    d = {w["automation"]: w for w in A.due_windows(paris(2026, 11, 24, 3))}                       # mardi avant 6 h : la veille n'est pas encore échue
    assert d["daily_report"]["window"] == "2026-11-22" and d["weekly_report"]["window"] == "2026-W47"
    assert {w["automation"]: w["window"] for w in A.due_windows(paris(2026, 11, 23, 5))}["weekly_report"] == "2026-W46"   # lundi avant 6 h : semaine W47 pas encore échue
    assert {w["automation"]: w["window"] for w in A.due_windows(paris(2026, 11, 23, 7))}["weekly_report"] == "2026-W47"
    assert {w["automation"]: w["window"] for w in A.due_windows(paris(2026, 12, 31, 7))}["weekly_report"] == "2026-W52"    # changement d'année : semaine ISO, pas année civile
    assert {w["automation"]: w["window"] for w in A.due_windows(paris(2027, 1, 4, 7))}["weekly_report"] == "2026-W53"       # 2026 compte 53 semaines ISO


def test_a_report_runs_late_still_covers_exactly_its_window():
    repo, g = MemoryRepo(), gw()
    late = paris(2026, 11, 26, 15)                                                               # jeudi : rattrapage
    res = run(A.tick(repo, g, "TOK-SVC", late))
    reps = {r["automation"]: r for r in res}
    daily = next(v["view"] for v in repo.reports.values() if v["view"]["kind"] == "daily")
    weekly = next(v["view"] for v in repo.reports.values() if v["view"]["kind"] == "weekly")
    assert daily["period"]["label"] == "journée du 2026-11-25" and weekly["period"]["label"] == "semaine du 2026-11-16 au 2026-11-22"
    assert daily["generated_at"] == late.isoformat()                                            # la date de génération reste la vraie
    assert reps["daily_report"]["state"] == "done" and reps["weekly_report"]["state"] == "done"


def test_the_period_is_stable_across_the_daylight_saving_change():
    w = {w["automation"]: w for w in A.due_windows(paris(2026, 3, 30, 10))}["daily_report"]       # le 29 mars 2026 compte 23 h
    repo, g = MemoryRepo(), gw()
    run(A.run_report_window(repo, g, "T", w, paris(2026, 3, 30, 10), "scheduler"))
    rep = next(v["view"] for v in repo.reports.values())
    assert rep["period"]["label"] == "journée du 2026-03-29" and (datetime.fromisoformat(rep["period"]["end"].replace("Z", "+00:00")) - datetime.fromisoformat(rep["period"]["start"].replace("Z", "+00:00"))) == timedelta(hours=23)


# ------------------------------------------------------------------------------------------------------------------- idempotence
def test_a_window_is_executed_once_even_if_the_tick_runs_again_or_on_two_replicas():
    repo, g = MemoryRepo(), gw()
    now = paris(2026, 11, 24, 10)
    first = run(A.tick(repo, g, "T", now))
    second = run(A.tick(repo, g, "T", now + timedelta(minutes=1)))
    assert [r["state"] for r in first[:2]] == ["done", "done"] and [r["state"] for r in second[:2]] == ["skipped", "skipped"]
    n_reports = len(repo.reports)
    async def both():
        return await asyncio.gather(A.run_report_window(repo, g, "T", A.due_windows(now)[0], now, "r1"), A.run_report_window(repo, g, "T", A.due_windows(now)[0], now, "r2"))
    a, b = run(both())
    assert {a["state"], b["state"]} == {"skipped"} and len(repo.reports) == n_reports


def test_an_incomplete_run_is_retried_after_the_delay_at_most_three_times():
    repo = MemoryRepo()
    g = gw(**{"/v1/orders": ToolError("API en erreur (503)")})
    w = A.due_windows(paris(2026, 11, 24, 10))[0]
    now = paris(2026, 11, 24, 10)
    assert run(A.run_report_window(repo, g, "T", w, now, "s"))["state"] == "partial"
    assert run(A.run_report_window(repo, g, "T", w, now, "s"))["state"] == "skipped"            # trop tôt
    for expected in ("partial", "partial", "skipped"):
        repo._rc()["clock"] += 700
        assert run(A.run_report_window(repo, g, "T", w, now, "s"))["state"] == expected         # 2e et 3e tentatives, puis plus rien
    assert len(repo.runs) == 1                                                                  # une seule ligne d'exécution pour la fenêtre


def test_a_crashed_run_is_reclaimed_only_after_thirty_minutes():
    repo, g = MemoryRepo(), gw()
    w = A.due_windows(paris(2026, 11, 24, 10))[0]
    assert run(repo.start_automation_run(w["automation"], w["window"], "s")) is not None       # démarrée puis processus arrêté : reste « running »
    assert run(A.run_report_window(repo, g, "T", w, paris(2026, 11, 24, 10), "s2"))["state"] == "skipped"
    repo._rc()["clock"] += 1900
    assert run(A.run_report_window(repo, g, "T", w, paris(2026, 11, 24, 10), "s2"))["state"] == "done"


def test_an_unexpected_error_is_recorded_as_failed_not_lost():
    repo, g = MemoryRepo(), gw()

    async def boom(*a, **k):
        raise RuntimeError("base indisponible")
    repo.save_report = boom
    r = run(A.run_report_window(repo, g, "T", A.due_windows(paris(2026, 11, 24, 10))[0], paris(2026, 11, 24, 10), "s"))
    assert r["state"] == "failed" and r["error"] == "RuntimeError" and next(iter(repo.runs.values()))["state"] == "failed"


# ----------------------------------------------------------------------------------------------------------- stock sous seuil
def test_low_stock_creates_a_proposed_plan_never_a_physical_quantity_and_is_idempotent_per_situation():
    repo, g = MemoryRepo(), gw()
    now = paris(2026, 11, 24, 10)
    ev = run(A.low_stock_event(repo, g, "T", now, "s"))
    assert ev["state"] == "done"
    rep = next(v["view"] for v in repo.reports.values() if v["view"]["trigger"] == "event")
    assert rep["sections"]["low_stock"]["lines_below_threshold"] == 2 and rep["suggested_actions"][0]["type"] == "REPLENISHMENT_PROPOSAL" and rep["suggested_actions"][0]["executes"] is False
    assert all(c["method"] == "GET" for c in g.calls)                                           # aucune écriture de stock, ni réception, ni ajustement
    assert run(A.low_stock_event(repo, g, "T", now, "s"))["state"] == "skipped"                 # même situation : même exécution
    worse = [{**INVENTORY[0], "quantity_available": 1, "quantity_on_hand": 2}, INVENTORY[1]]
    g2 = gw(**{"/v1/inventory": {"items": worse, "total": 2}})
    assert run(A.low_stock_event(repo, g2, "T", now, "s"))["state"] == "done" and len([v for v in repo.reports.values() if v["view"]["trigger"] == "event"]) == 2   # situation différente : nouveau plan, ancien conservé


def test_no_event_when_nothing_is_below_threshold_and_a_service_error_is_not_an_empty_list():
    repo = MemoryRepo()
    assert run(A.low_stock_event(repo, gw(**{"/v1/inventory": {"items": [INVENTORY[2]], "total": 1}}), "T", paris(2026, 11, 24, 10), "s")) is None
    res = run(A.tick(repo, gw(**{"/v1/inventory": ToolError("API en erreur (503)")}), "T", paris(2026, 11, 24, 10)))
    low = res[-1]
    assert low["automation"] == "low_stock_replenishment" and low["state"] == "failed"          # pas de « rien à signaler » sur une erreur de lecture


# --------------------------------------------------------------------------------------------------------- identité de service
def test_without_a_configured_service_client_the_scheduler_stays_not_configured_and_runs_nothing():
    s = Settings()
    ident = A.ServiceIdentity(s)
    assert ident.configured is False and ident.state()["state"] == "NOT_CONFIGURED"

    class App:
        class state:
            settings = s
            identity = ident
            repo = MemoryRepo()
    assert run(asyncio.wait_for(A.scheduler(App), 2)) is None and App.state.repo.__dict__.get("runs") is None


def test_the_service_token_is_cached_until_expiry_and_a_refusal_is_reported_not_hidden():
    s = Settings(automation_client_id="reloop-assistant-automation", automation_client_secret="x" * 12)
    calls = []

    def handler(req):
        calls.append(req)
        return httpx.Response(200, json={"access_token": "TOK", "expires_in": 300})
    ident = A.ServiceIdentity(s, httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    assert ident.state()["state"] == "CONFIGURED_UNTESTED"
    assert run(ident.token()) == "TOK" and run(ident.token()) == "TOK" and len(calls) == 1 and ident.state()["state"] == "READY"
    denied = A.ServiceIdentity(s, httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(401, json={}))))
    try:
        run(denied.token())
        raise AssertionError("un refus doit lever une erreur")
    except ToolError:
        assert denied.state()["state"] == "UNAVAILABLE" and "401" in denied.state()["detail"]
    assert "x" * 12 not in repr(s)                                                              # le secret n'apparaît jamais dans la représentation des réglages


def test_scheduled_reports_are_readable_only_by_roles_that_read_every_source():
    repo, g = MemoryRepo(), gw()
    run(A.run_report_window(repo, g, "T", A.due_windows(paris(2026, 11, 24, 10))[0], paris(2026, 11, 24, 10), "s"))
    rid = next(iter(repo.reports.values()))["id"]
    assert run(repo.get_report("u-analyst", rid, shared=True)) is not None
    assert run(repo.get_report("u-sales", rid, shared=False)) is None
    assert run(repo.get_report_file("u-sales", rid, "csv", shared=False)) is None

"""Outils de rapport de l'assistant interne : droits par rôle, calcul sans modèle, persistance idempotente, isolation entre utilisateurs, brouillons d'actions sans effet."""
import asyncio
from datetime import datetime, timezone
from pathlib import Path

from app.core.config import Settings
from app.exceptions import ToolDenied
from app.services import report_service, reporting
from app.services.customer_tools import build_customer_registry
from app.services.docs import Corpus
from app.services.tools import ToolContext, build_registry, execute
from conftest import FakeGateway, MemoryRepo
from test_reporting import INVENTORY, ORDERS, REPAIRS, NOW

CORPUS = Corpus(Path(__file__).resolve().parents[2] / "corpus")


def run(c):
    return asyncio.run(c)


def ctx(gw, roles=("admin",), sub="u1", repo=None):
    return ToolContext(sub=sub, username=sub, roles=frozenset(roles), token="JETON", gateway=gw, corpus=CORPUS, repo=repo or MemoryRepo(), conversation_id="c1", task_id="t1", settings=Settings(), now=lambda: NOW)


def gw():
    return FakeGateway({"/v1/orders": {"items": ORDERS, "total": 6}, "/v1/repairs": {"items": REPAIRS, "total": 4}, "/v1/inventory": {"items": INVENTORY, "total": 3}})


def test_report_tools_are_registered_for_staff_and_absent_from_the_customer_registry():
    reg = build_registry()
    assert {"get_activity_summary", "analyze_low_stock", "generate_report"} <= set(reg)
    assert not ({"get_activity_summary", "analyze_low_stock", "generate_report"} & set(build_customer_registry()))
    assert not reg["generate_report"].allowed({"customer"}) and reg["generate_report"].allowed({"sales"}) and not reg["analyze_low_stock"].allowed({"sales"})


def test_a_customer_cannot_run_a_report_tool_even_if_asked():
    st, out, msg = run(execute(ctx(gw(), roles=("customer",)), build_registry()["generate_report"], {}))
    assert st == "denied" and out is None


def test_activity_summary_is_computed_by_code_with_sources_and_suggested_drafts():
    st, out, _ = run(execute(ctx(gw()), build_registry()["get_activity_summary"], {"period": "yesterday"}))
    assert st == "ok" and out.data["sections"]["orders"]["revenue_eur"] == 400.0 and out.data["sections"]["repairs"]["blocked_count"] == 2
    assert {s["api"] for s in out.data["sources"]} == {"GET /v1/orders", "GET /v1/repairs"}
    types = {a["type"] for a in out.data["suggested_actions"]}
    assert types == {"REVIEW_DECLINED_PAYMENTS", "UNBLOCK_REPAIRS"} and all(a["executes"] is False and a["status"] == "DRAFT" for a in out.data["suggested_actions"])


def test_low_stock_analysis_proposes_a_replenishment_but_creates_no_physical_stock():
    g = gw()
    st, out, _ = run(execute(ctx(g), build_registry()["analyze_low_stock"], {}))
    assert st == "ok" and out.data["sections"]["low_stock"]["lines_below_threshold"] == 2
    assert all(c["method"] == "GET" for c in g.calls)                                   # lecture seule : aucun appel d'écriture vers le stock
    draft = out.data["suggested_actions"][0]
    assert draft["type"] == "REPLENISHMENT_PROPOSAL" and draft["executes"] is False and "PAS un stock reçu" in draft["text"]


def test_a_denied_source_is_reported_as_unavailable_in_the_tool_output_not_as_zero():
    g = FakeGateway({"/v1/orders": ToolDenied(403, "refusé"), "/v1/repairs": {"items": [], "total": 0}})
    st, out, summary = run(execute(ctx(g, roles=("sales",)), build_registry()["get_activity_summary"], {}))
    assert st == "ok" and "orders" not in out.data["sections"] and out.data["unavailable"][0]["section"] == "orders" and "INDISPONIBLE" in summary and out.data["complete"] is False
    assert out.data["sections"]["repairs"]["repairs_total"] == 0                         # un VRAI zéro (API répondue, liste vide) reste un zéro


def test_generate_report_stores_verified_files_and_is_idempotent_per_period():
    repo = MemoryRepo()
    c = ctx(gw(), repo=repo)
    st, out, _ = run(execute(c, build_registry()["generate_report"], {"kind": "daily"}))
    assert st == "ok" and {f["format"] for f in out.data["files"]} == {"json", "csv", "md", "xlsx"} and all(f["verified"] for f in out.data["files"])
    rid = out.data["id"]
    st, out2, _ = run(execute(c, build_registry()["generate_report"], {"kind": "daily"}))
    assert out2.data["id"] == rid and len(repo.reports) == 1                              # rejeu : le même rapport, pas un doublon


def test_a_report_is_readable_only_by_its_author_and_unverified_files_are_not_served():
    repo = MemoryRepo()
    rep = run(report_service.generate_and_store(gw(), repo, "u1", "JETON", "daily", None, now=NOW))
    assert run(repo.get_report("u1", rep["id"])) is not None
    assert run(repo.get_report("u2", rep["id"])) is None and run(repo.get_report_file("u2", rep["id"], "csv")) is None
    key = next(iter(repo.reports))
    repo.reports[key]["files"]["csv"]["verified"] = False
    assert run(repo.get_report_file("u1", rep["id"], "csv")) is None                       # fichier non relu : jamais proposé
    assert run(repo.get_report_file("u1", rep["id"], "xlsx")) is not None

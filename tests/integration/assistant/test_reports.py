"""Rapports sur la pile RÉELLE : calcul déterministe comparé à un recalcul indépendant depuis les API métier, exports relus, isolation par auteur, droits partiels déclarés « indisponibles » (jamais zéro)."""
import io
import json
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from assistant_support import ASSISTANT, GATEWAY, H

REPORTS = f"{ASSISTANT}/v1/assistant/reports"
PAID = ("PAID", "PREPARING", "SHIPPED", "DELIVERED")


def create(token, **body):
    return httpx.post(REPORTS, json=body, headers=H(token), timeout=60)


def test_the_report_totals_equal_an_independent_recomputation_from_the_business_api(tokens):
    r = create(tokens["admin"], kind="on_demand", period="30d")
    assert r.status_code in (200, 201), r.text
    rep = r.json()
    assert r.status_code == 200 or r.headers["Location"] == f"/v1/assistant/reports/{rep['id']}"
    assert rep["period"]["timezone"] == "Europe/Paris" and rep["generated_at"] and {s["api"] for s in rep["sources"]} >= {"GET /v1/orders"}
    # recalcul indépendant : mêmes bornes (fournies par le rapport), lecture directe de l'API commandes avec le jeton de l'administrateur
    items, page = [], 1
    while True:
        d = httpx.get(f"{GATEWAY}/v1/orders", params={"from": rep["period"]["start"], "to": rep["period"]["end"], "page": page, "page_size": 100}, headers=H(tokens["admin"]), timeout=60).json()
        items += d["items"]
        if len(d["items"]) < 100:
            break
        page += 1
    o = rep["sections"]["orders"]
    assert o["orders_total"] == len(items)
    assert o["revenue_eur"] == round(sum(i["total_cents"] for i in items if i["status"] in PAID) / 100, 2)
    assert o["payments_declined"] == sum(1 for i in items if i["status"] == "PAYMENT_FAILED")


def test_every_listed_file_is_verified_and_the_xlsx_opens_as_a_real_workbook(tokens):
    rep = create(tokens["admin"], kind="on_demand", period="7d").json()
    assert {f["format"] for f in rep["files"]} == {"json", "csv", "md", "xlsx"} and all(f["verified"] for f in rep["files"])
    x = httpx.get(f"{REPORTS}/{rep['id']}/download", params={"format": "xlsx"}, headers=H(tokens["admin"]), timeout=60)
    assert x.status_code == 200 and x.content[:2] == b"PK" and x.headers["x-content-sha256"] == next(f["sha256"] for f in rep["files"] if f["format"] == "xlsx")
    from openpyxl import load_workbook
    wb = load_workbook(io.BytesIO(x.content), read_only=True)
    assert "Métadonnées" in wb.sheetnames
    csv = httpx.get(f"{REPORTS}/{rep['id']}/download", params={"format": "csv"}, headers=H(tokens["admin"]), timeout=60)
    assert csv.status_code == 200 and "# fuseau : Europe/Paris" in csv.content.decode("utf-8-sig")


def test_the_same_period_and_filters_give_the_same_report_not_a_duplicate(tokens):
    a = create(tokens["admin"], kind="weekly")
    b = create(tokens["admin"], kind="weekly")
    assert a.status_code == 201 or a.status_code == 200
    assert b.status_code == 200 and a.json()["id"] == b.json()["id"]


def test_a_report_belongs_to_its_author_another_staff_user_gets_404_and_a_customer_403(tokens):
    rep = create(tokens["admin"], kind="on_demand", period="today").json()
    assert httpx.get(f"{REPORTS}/{rep['id']}", headers=H(tokens["analyst"]), timeout=30).status_code == 404
    assert httpx.get(f"{REPORTS}/{rep['id']}/download", params={"format": "json"}, headers=H(tokens["analyst"]), timeout=30).status_code == 404
    assert httpx.get(f"{REPORTS}/{rep['id']}", headers=H(tokens["admin"]), timeout=30).status_code == 200
    assert httpx.get(REPORTS, headers=H(tokens["customer"]), timeout=30).status_code == 403
    assert create(tokens["customer"], kind="daily").status_code == 403
    ids = [i["id"] for i in httpx.get(REPORTS, headers=H(tokens["analyst"]), timeout=30).json()["items"]]
    assert rep["id"] not in ids


def test_missing_rights_on_one_source_make_that_section_unavailable_never_zero(tokens):
    rep = create(tokens["sales"], kind="on_demand", period="7d").json()          # le rôle sales ne lit pas le stock
    assert "low_stock" not in rep["sections"] and any(u["section"] == "low_stock" for u in rep["unavailable"]) and rep["complete"] is False
    assert "orders" in rep["sections"]


def test_invalid_periods_and_unknown_fields_are_refused(tokens):
    httpx.delete(f"{ASSISTANT}/v1/assistant/preferences", headers=H(tokens["admin"]), timeout=30)       # sans préférence explicite de période, une période est exigée
    now = datetime.now(timezone.utc)
    assert create(tokens["admin"], kind="on_demand").status_code == 422                                              # ni période ni bornes
    assert create(tokens["admin"], kind="on_demand", start=(now - timedelta(days=200)).isoformat(), end=now.isoformat()).status_code == 422   # plus de 92 jours
    assert create(tokens["admin"], kind="on_demand", period="7d", customer_id=3).status_code == 422                   # champ inconnu
    assert create(tokens["admin"], kind="on_demand", start="2026-01-01T00:00:00", end="2026-01-02T00:00:00").status_code == 422   # date sans fuseau


def test_the_assistant_lists_the_report_tools_to_staff_only(tokens):
    st = httpx.get(f"{ASSISTANT}/v1/assistant/status", headers=H(tokens["admin"]), timeout=30).json()
    assert {"get_activity_summary", "analyze_low_stock", "generate_report"} <= set(st["tools"])
    cst = httpx.get(f"{ASSISTANT}/v1/customer-assistant/status", headers=H(tokens["customer"]), timeout=30).json()
    assert not ({"get_activity_summary", "analyze_low_stock", "generate_report"} & set(json.dumps(cst)))


# ---- automatisations (étape D) -----------------------------------------------------------------------------------------------------
AUTO = f"{ASSISTANT}/v1/assistant/automations"


def test_automations_report_an_unconfigured_service_identity_honestly_and_staff_roles_are_limited(tokens):
    st = httpx.get(AUTO, headers=H(tokens["admin"]), timeout=30)
    assert st.status_code == 200
    d = st.json()
    assert d["identity"]["state"] in ("NOT_CONFIGURED", "CONFIGURED_UNTESTED", "READY", "UNAVAILABLE")
    if d["identity"]["state"] == "NOT_CONFIGURED":
        assert d["scheduler"]["running"] is False                                   # aucune exécution silencieuse sous une autre identité
    assert {a["name"] for a in d["automations"]} == {"daily_report", "weekly_report", "low_stock_replenishment"} and "jamais envoyés" in d["sending"]
    assert httpx.get(AUTO, headers=H(tokens["analyst"]), timeout=30).status_code == 200
    for who in ("sales", "logistics", "customer"):
        assert httpx.get(AUTO, headers=H(tokens[who]), timeout=30).status_code == 403
    assert httpx.post(f"{AUTO}/run", headers=H(tokens["analyst"]), timeout=30).status_code == 403


def test_a_manual_run_is_idempotent_per_window_and_scheduled_reports_are_shared_with_admin_and_analyst_only(tokens):
    first = httpx.post(f"{AUTO}/run", headers=H(tokens["admin"]), timeout=180)
    assert first.status_code == 200, first.text
    res = {r["automation"]: r for r in first.json()["results"]}
    assert {"daily_report", "weekly_report"} <= set(res) and all(r["state"] in ("done", "partial", "skipped") for r in res.values())
    second = httpx.post(f"{AUTO}/run", headers=H(tokens["admin"]), timeout=180).json()["results"]
    assert all(r["state"] == "skipped" for r in second if r["automation"] in ("daily_report", "weekly_report"))     # même fenêtre : rien de plus
    daily_id = next((r["report_id"] for r in first.json()["results"] if r["automation"] == "daily_report" and "report_id" in r), None)
    if daily_id is None:                                                           # fenêtre déjà traitée lors d'une exécution précédente : on la retrouve dans l'historique
        runs = httpx.get(AUTO, headers=H(tokens["admin"]), timeout=30).json()["runs"]
        daily_id = next(r["detail"]["report_id"] for r in runs if r["automation"] == "daily_report" and r["detail"].get("report_id"))
    assert httpx.get(f"{REPORTS}/{daily_id}", headers=H(tokens["analyst"]), timeout=30).status_code == 200
    assert httpx.get(f"{REPORTS}/{daily_id}", headers=H(tokens["admin"]), timeout=30).status_code == 200
    for who in ("sales", "logistics"):
        assert httpx.get(f"{REPORTS}/{daily_id}", headers=H(tokens[who]), timeout=30).status_code == 404
        assert httpx.get(f"{REPORTS}/{daily_id}/download", params={"format": "csv"}, headers=H(tokens[who]), timeout=30).status_code == 404
    assert httpx.get(f"{REPORTS}/{daily_id}/download", params={"format": "xlsx"}, headers=H(tokens["analyst"]), timeout=30).status_code == 200

"""Rapports : calculs de référence vérifiés à la main, périodes et fuseau, données indisponibles jamais transformées en zéro, exports relus. Sans réseau."""
import asyncio
from datetime import datetime, timezone

import pytest

from app.exceptions import ToolDenied, ToolError
from app.services import exports, reporting as R
from conftest import FakeGateway


def run(c):
    return asyncio.run(c)


NOW = datetime(2026, 11, 24, 10, 0, tzinfo=timezone.utc)
ORDERS = [
    {"id": 1, "status": "PAID", "total_cents": 10000, "created_at": "2026-11-23T09:00:00Z"},
    {"id": 2, "status": "DELIVERED", "total_cents": 25050, "created_at": "2026-11-23T10:00:00Z"},
    {"id": 3, "status": "PAYMENT_FAILED", "total_cents": 99900, "created_at": "2026-11-23T11:00:00Z"},
    {"id": 4, "status": "CANCELLED", "total_cents": 5000, "created_at": "2026-11-23T12:00:00Z"},
    {"id": 5, "status": "SHIPPED", "total_cents": 4950, "created_at": "2026-11-23T13:00:00Z"},
    {"id": 6, "status": "PAYMENT_FAILED", "total_cents": 1000, "created_at": "2026-11-23T14:00:00Z"},
]
REPAIRS = [
    {"id": "11111111-aaaa-bbbb-cccc-000000000001", "status": "NO_MATCH", "equipment_model": "X100", "created_at": "2026-11-10T08:00:00Z", "category": "PUMP"},
    {"id": "22222222-aaaa-bbbb-cccc-000000000002", "status": "SUBMITTED", "equipment_model": "Y200", "created_at": "2026-11-23T08:00:00Z"},        # récent : pas bloqué
    {"id": "33333333-aaaa-bbbb-cccc-000000000003", "status": "MATCHED", "equipment_model": "Z300", "created_at": "2026-11-20T08:00:00Z"},          # 4 jours : en attente prolongée
    {"id": "44444444-aaaa-bbbb-cccc-000000000004", "status": "COMPLETED", "equipment_model": "W", "created_at": "2026-10-01T08:00:00Z"},
]
INVENTORY = [
    {"product_id": 7, "warehouse_id": 3, "quantity_on_hand": 4, "quantity_reserved": 1, "quantity_available": 3, "reorder_threshold": 5},      # sous le seuil
    {"product_id": 8, "warehouse_id": 3, "quantity_on_hand": 0, "quantity_reserved": 0, "quantity_available": 0, "reorder_threshold": 5},      # rupture
    {"product_id": 9, "warehouse_id": 3, "quantity_on_hand": 50, "quantity_reserved": 2, "quantity_available": 48, "reorder_threshold": 5},   # confortable
]


def gw(**over):
    base = {"/v1/orders": {"items": ORDERS, "total": len(ORDERS), "page": 1, "page_size": 100}, "/v1/repairs": {"items": REPAIRS, "total": len(REPAIRS)},
            "/v1/inventory": {"items": INVENTORY, "total": 3}}
    base.update(over)
    return FakeGateway(base)


def test_orders_figures_match_hand_computed_reference_values():
    sec = R.orders_section(ORDERS, False)
    # CA = PAID 100,00 + DELIVERED 250,50 + SHIPPED 49,50 = 400,00 ; 3 commandes payées ; panier moyen 133,33 ; 2 paiements refusés ; les annulées et refusées n'entrent pas dans le CA
    assert sec["orders_total"] == 6 and sec["paid_orders"] == 3 and sec["revenue_eur"] == 400.0 and sec["average_basket_eur"] == 133.33
    assert sec["payments_declined"] == 2 and sec["by_status"] == {"CANCELLED": 1, "DELIVERED": 1, "PAID": 1, "PAYMENT_FAILED": 2, "SHIPPED": 1}


def test_blocked_repairs_and_low_stock_follow_their_stated_definitions():
    rep = R.repairs_section(REPAIRS, NOW)
    assert rep["blocked_count"] == 2 and [b["ref"] for b in rep["blocked"]] == ["11111111", "33333333"] and rep["blocked"][0]["age_days"] == 14
    low = R.low_stock_section(INVENTORY)
    assert low["lines_below_threshold"] == 2 and [i["product_id"] for i in low["items"]] == [8, 7]
    assert low["items"][0]["severity"] == "RUPTURE" and low["items"][0]["suggested_reorder_quantity"] == 10 and low["items"][1]["shortage"] == 2
    assert "aucune quantité physique" in low["note"]                                         # une alerte ne crée jamais de stock


def test_a_zero_value_is_not_confused_with_missing_data_in_stock_lines():
    assert R.low_stock_section([{"product_id": 1, "warehouse_id": 1, "quantity_available": None, "reorder_threshold": 5}])["lines_below_threshold"] == 0   # donnée absente : ligne ignorée, pas « 0 »


def test_periods_use_whole_civil_days_in_paris_across_the_daylight_saving_change():
    s, e, label = R.period_range("daily", None, datetime(2026, 3, 29, 10, 0, tzinfo=timezone.utc))
    assert (e - s).total_seconds() == 24 * 3600 and s.isoformat() == "2026-03-27T23:00:00+00:00" and "2026-03-28" in label       # la veille du passage à l'heure d'été : 24 h
    s, e, _ = R.period_range("daily", None, datetime(2026, 3, 30, 10, 0, tzinfo=timezone.utc))
    assert (e - s).total_seconds() == 23 * 3600                                                                              # le jour du changement d'heure ne compte que 23 h
    s, e, label = R.period_range("weekly", None, NOW)
    assert (e - s).days == 7 and "2026-11-17" in label
    with pytest.raises(ToolError):
        R.period_range("on_demand", None, NOW, datetime(2026, 1, 1, tzinfo=timezone.utc), datetime(2026, 8, 1, tzinfo=timezone.utc))      # plus de 92 jours
    with pytest.raises(ToolError):
        R.period_range("on_demand", "annee", NOW)


def test_a_full_report_carries_period_timezone_filters_sources_and_generation_time():
    rep = run(R.build_report(gw(), "JETON", "daily", None, NOW, {"status": ""}))
    assert rep["period"]["timezone"] == "Europe/Paris" and rep["period"]["end_exclusive"] is True and rep["generated_at"] == NOW.isoformat() and rep["complete"] is True
    assert {s["api"] for s in rep["sources"]} == {"GET /v1/orders", "GET /v1/repairs", "GET /v1/inventory"} and all(s["fetched_at"] for s in rep["sources"])
    assert rep["filters"] == {} and set(rep["sections"]) == {"orders", "repairs", "low_stock"} and rep["unavailable"] == []


def test_a_service_error_or_missing_right_makes_the_section_unavailable_never_zero():
    g = gw(**{"/v1/orders": ToolError("API en erreur (503)"), "/v1/inventory": ToolDenied(403, "accès refusé par l'API pour cet utilisateur")})
    rep = run(R.build_report(g, "JETON", "weekly", None, NOW))
    assert "orders" not in rep["sections"] and "low_stock" not in rep["sections"] and "repairs" in rep["sections"]       # aucune section « 0 commande »
    assert {u["section"] for u in rep["unavailable"]} == {"orders", "low_stock"} and rep["complete"] is False
    assert any("503" in u["reason"] for u in rep["unavailable"]) and any("droits" in u["reason"] for u in rep["unavailable"])


def test_pagination_is_followed_and_a_read_limit_is_declared_not_hidden():
    many = [{"id": i, "status": "PAID", "total_cents": 100, "created_at": "2026-11-23T09:00:00Z"} for i in range(250)]

    def pages(params):
        p = params["page"]
        return {"items": many[(p - 1) * 100:p * 100], "total": 250}
    rep = run(R.build_report(gw(**{"/v1/orders": pages}), "JETON", "on_demand", "7d", NOW, sections=("orders",)))
    assert rep["sections"]["orders"]["orders_total"] == 250 and rep["sections"]["orders"]["revenue_eur"] == 250.0 and rep["sections"]["orders"]["truncated"] is False

    def endless(params):
        return {"items": many[:100], "total": 10_000}
    rep = run(R.build_report(gw(**{"/v1/orders": endless}), "JETON", "on_demand", "7d", NOW, sections=("orders",)))
    assert rep["sections"]["orders"]["truncated"] is True and rep["complete"] is False and rep["sources"][0]["truncated"] is True


def test_every_export_is_generated_then_reread_and_matches_the_report():
    rep = run(R.build_report(gw(), "JETON", "daily", None, NOW))
    files = exports.render_all(rep)
    assert set(files) == {"json", "csv", "md", "xlsx"} and all(f["verified"] for f in files.values()), {k: v["verification"] for k, v in files.items()}
    assert files["xlsx"]["content"][:2] == b"PK"                                           # un vrai classeur (archive), pas du texte renommé
    csv_text = files["csv"]["content"].decode("utf-8-sig")
    assert "# période :" in csv_text and "# fuseau : Europe/Paris" in csv_text and "orders;revenue_eur;400.0" in csv_text


def test_verification_detects_a_corrupted_or_altered_file():
    rep = run(R.build_report(gw(), "JETON", "daily", None, NOW))
    files = exports.render_all(rep)
    ok, _ = exports.verify("csv", files["csv"]["content"].replace(b"400.0", b"401.0"), rep)
    assert ok is False
    ok, detail = exports.verify("xlsx", b"ceci n'est pas un classeur", rep)
    assert ok is False and "relecture impossible" in detail
    assert exports.verify("md", files["md"]["content"].replace(b"133.33", b"999"), rep)[0] is False


def test_unavailable_sections_are_written_in_every_export_with_their_cause():
    g = gw(**{"/v1/orders": ToolError("API en erreur (503)")})
    rep = run(R.build_report(g, "JETON", "daily", None, NOW))
    files = exports.render_all(rep)
    assert all(f["verified"] for f in files.values())
    assert b"INDISPONIBLE" in files["csv"]["content"] and "503" in files["md"]["content"].decode() and b"NON : voir sections" in files["csv"]["content"]

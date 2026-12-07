"""Rapports : CALCUL DÉTERMINISTE à partir des API métier, avec les droits de l'utilisateur. Le modèle ne calcule rien : il peut expliquer le résultat, jamais le produire.

Chaque rapport porte : période (UTC et fuseau Europe/Paris), filtres, sources (API lue, filtres effectifs, date de lecture), date de génération et sections INDISPONIBLES avec leur cause.
Une erreur de service ou un droit absent n'est JAMAIS transformé en zéro : la section est déclarée indisponible et n'entre dans aucun total.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from ..exceptions import ToolDenied, ToolError

PARIS = ZoneInfo("Europe/Paris")
TZ_NAME = "Europe/Paris"
PAID_STATUSES = ("PAID", "PREPARING", "SHIPPED", "DELIVERED")          # définition du chiffre d'affaires : commandes dont le paiement est confirmé
MAX_PAGES = 20                                                          # borne de lecture : au-delà, la section le dit (« tronquée »), elle ne devient pas fausse en silence
BLOCKED_REPAIR_STATUSES = ("NO_MATCH",)
STALE_REPAIR_DAYS = 3                                                   # un dossier soumis ou proposé depuis plus de N jours sans suite est « en attente prolongée »


def period_range(kind: str, period: str | None, now: datetime, start: datetime | None = None, end: datetime | None = None) -> tuple[datetime, datetime, str]:
    """Bornes UTC [début, fin[ et libellé. daily = la veille civile Europe/Paris (jour complet) ; weekly = les 7 jours civils complets précédents ; on_demand = période nommée ou bornes explicites."""
    local = now.astimezone(PARIS)
    today0 = datetime.combine(local.date(), datetime.min.time(), tzinfo=PARIS)
    if kind == "daily":
        s, e, label = today0 - timedelta(days=1), today0, f"journée du {(today0 - timedelta(days=1)).date().isoformat()}"
    elif kind == "weekly":
        s, e, label = today0 - timedelta(days=7), today0, f"semaine du {(today0 - timedelta(days=7)).date().isoformat()} au {(today0 - timedelta(days=1)).date().isoformat()}"
    else:
        if start and end:
            if end <= start or (end - start) > timedelta(days=92):
                raise ToolError("période invalide : la fin doit suivre le début et la durée ne peut dépasser 92 jours")
            return start.astimezone(timezone.utc), end.astimezone(timezone.utc), f"du {start.astimezone(PARIS).date().isoformat()} au {end.astimezone(PARIS).date().isoformat()}"
        p = period or "7d"
        if p == "today":
            s, e, label = today0, today0 + timedelta(days=1), "aujourd'hui (Europe/Paris, jour en cours)"
        elif p == "yesterday":
            s, e, label = today0 - timedelta(days=1), today0, "hier (Europe/Paris)"
        elif p == "7d":
            s, e, label = today0 - timedelta(days=6), today0 + timedelta(days=1), "7 derniers jours (jour en cours inclus)"
        elif p == "30d":
            s, e, label = today0 - timedelta(days=29), today0 + timedelta(days=1), "30 derniers jours (jour en cours inclus)"
        else:
            raise ToolError("période inconnue")
    return s.astimezone(timezone.utc), e.astimezone(timezone.utc), label


def _iso(d: datetime) -> str:
    return d.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _cents(v: Any) -> int:
    return int(v) if isinstance(v, (int, float)) else 0


def orders_section(items: list[dict], truncated: bool) -> dict[str, Any]:
    """Calculs de référence sur les commandes de la période (fonction pure, testée contre des valeurs calculées à la main)."""
    by_status: dict[str, int] = {}
    revenue = 0
    paid_n = 0
    for o in items:
        by_status[o["status"]] = by_status.get(o["status"], 0) + 1
        if o["status"] in PAID_STATUSES:
            revenue += _cents(o.get("total_cents"))
            paid_n += 1
    return {"orders_total": len(items), "by_status": dict(sorted(by_status.items())), "payments_declined": by_status.get("PAYMENT_FAILED", 0), "paid_orders": paid_n,
            "revenue_eur": round(revenue / 100, 2), "average_basket_eur": round(revenue / paid_n / 100, 2) if paid_n else None,
            "revenue_definition": "somme des commandes au paiement confirmé (" + ", ".join(PAID_STATUSES) + ")", "truncated": truncated}


def repairs_section(items: list[dict], now: datetime) -> dict[str, Any]:
    """Dossiers bloqués : sans pièce compatible (NO_MATCH) ou soumis/proposés depuis plus de STALE_REPAIR_DAYS jours sans suite. Âge calculé à la date de génération."""
    by_status: dict[str, int] = {}
    blocked: list[dict] = []
    for r in items:
        by_status[r["status"]] = by_status.get(r["status"], 0) + 1
        created = datetime.fromisoformat(r["created_at"].replace("Z", "+00:00"))
        age = (now - created).days
        if r["status"] in BLOCKED_REPAIR_STATUSES or (r["status"] in ("SUBMITTED", "MATCHED") and age >= STALE_REPAIR_DAYS):
            blocked.append({"ref": r["id"].split("-")[0], "id": r["id"], "status": r["status"], "equipment_model": r["equipment_model"], "age_days": age, "category": r.get("category")})
    blocked.sort(key=lambda x: -x["age_days"])
    return {"repairs_total": len(items), "by_status": dict(sorted(by_status.items())), "blocked_count": len(blocked), "blocked": blocked[:25],
            "blocked_definition": f"NO_MATCH, ou SUBMITTED/MATCHED depuis {STALE_REPAIR_DAYS} jours ou plus"}


def low_stock_section(lines: list[dict]) -> dict[str, Any]:
    """Références sous leur seuil de réapprovisionnement. La quantité de réapprovisionnement est une PROPOSITION (jamais une quantité physique) : seuil × 2 − disponible."""
    rows = []
    for l in lines:
        avail = l.get("quantity_available")
        thr = l.get("reorder_threshold")
        if not isinstance(avail, int) or not isinstance(thr, int) or avail > thr:
            continue
        rows.append({"product_id": l["product_id"], "warehouse_id": l["warehouse_id"], "on_hand": l.get("quantity_on_hand"), "reserved": l.get("quantity_reserved"), "available": avail, "threshold": thr,
                     "shortage": max(0, thr - avail), "suggested_reorder_quantity": max(0, thr * 2 - avail), "severity": "RUPTURE" if avail <= 0 else "SOUS_SEUIL"})
    rows.sort(key=lambda r: (r["available"] - r["threshold"], r["product_id"]))
    return {"lines_below_threshold": len(rows), "items": rows[:50], "note": "quantités suggérées = PROPOSITION d'approvisionnement (intention d'achat à valider) ; aucune quantité physique n'est créée par un rapport ou une alerte",
            "truncated": len(rows) > 50}


async def _read_pages(gw: Any, path: str, token: str, params: dict, sources: list, now: datetime) -> tuple[list[dict], bool, int | None]:
    items: list[dict] = []
    total = None
    for page in range(1, MAX_PAGES + 1):
        data = await gw.request("GET", path, token, params={**params, "page": page, "page_size": 100})
        total = data.get("total", total)
        batch = data.get("items", [])
        items += batch
        if len(batch) < 100 or (total is not None and len(items) >= total):
            sources.append({"api": f"GET {path}", "filters": {k: v for k, v in params.items() if k != "sort"}, "fetched_at": now.isoformat(), "rows_read": len(items), "total_reported": total})
            return items, False, total
    sources.append({"api": f"GET {path}", "filters": params, "fetched_at": now.isoformat(), "rows_read": len(items), "total_reported": total, "truncated": True})
    return items, True, total


async def _safe(name: str, coro: Any, unavailable: list[dict]) -> Any:
    try:
        return await coro
    except ToolDenied as e:
        unavailable.append({"section": name, "reason": f"droits insuffisants pour cette source ({e.message})" if hasattr(e, "message") else "droits insuffisants pour cette source"})
    except ToolError as e:
        unavailable.append({"section": name, "reason": f"source indisponible : {e}"})
    except Exception as e:  # noqa: BLE001
        unavailable.append({"section": name, "reason": f"erreur inattendue : {type(e).__name__}"})
    return None


async def build_report(gw: Any, token: str, kind: str, period: str | None, now: datetime, filters: dict | None = None, start: datetime | None = None,
                       end: datetime | None = None, sections: tuple[str, ...] = ("orders", "repairs", "low_stock"), period_ref: datetime | None = None) -> dict[str, Any]:
    """`period_ref` ancre le calcul de la PÉRIODE (rattrapage d'une fenêtre passée) ; `now` reste la date de génération, de lecture des sources et du calcul des âges."""
    s, e, label = period_range(kind, period, period_ref or now, start, end)
    filters = {k: v for k, v in (filters or {}).items() if v not in (None, "")}
    sources: list[dict] = []
    unavailable: list[dict] = []
    out: dict[str, Any] = {}

    async def orders():
        params: dict[str, Any] = {"from": _iso(s), "to": _iso(e), "sort": "created_desc"}
        if filters.get("status"):
            params["status"] = filters["status"]
        items, trunc, _ = await _read_pages(gw, "/v1/orders", token, params, sources, now)
        return orders_section(items, trunc)

    async def repairs():
        params: dict[str, Any] = {}
        if filters.get("repair_status"):
            params["status"] = filters["repair_status"]
        items, trunc, _ = await _read_pages(gw, "/v1/repairs", token, params, sources, now)
        r = repairs_section(items, now)
        r["truncated"] = trunc
        r["scope_note"] = "tous les dossiers visibles (état à la date de génération, indépendant de la période)"
        return r

    async def low_stock():
        data = await gw.request("GET", "/v1/inventory", token, params={"low_only": "true", "page_size": 100})
        sources.append({"api": "GET /v1/inventory", "filters": {"low_only": True}, "fetched_at": now.isoformat(), "rows_read": len(data.get("items", [])), "total_reported": data.get("total")})
        return low_stock_section(data.get("items", []))

    for name, fn in (("orders", orders), ("repairs", repairs), ("low_stock", low_stock)):
        if name in sections:
            res = await _safe(name, fn(), unavailable)
            if res is not None:
                out[name] = res
    return {"kind": kind, "title": {"daily": "Rapport journalier", "weekly": "Rapport hebdomadaire", "on_demand": "Rapport à la demande"}[kind],
            "period": {"label": label, "start": _iso(s), "end": _iso(e), "timezone": TZ_NAME, "end_exclusive": True}, "filters": filters, "sections": out, "sources": sources,
            "unavailable": unavailable, "generated_at": now.isoformat(), "complete": not unavailable and not any(v.get("truncated") for v in out.values())}


def draft_actions(report: dict) -> list[dict[str, Any]]:
    """BROUILLONS d'actions métier déduits des chiffres du rapport (règles fixes, sans modèle). Rien n'est exécuté : chaque brouillon indique la page à ouvrir et ce qu'il faudrait décider."""
    out: list[dict[str, Any]] = []
    sec = report.get("sections", {})
    o = sec.get("orders")
    if o and o["payments_declined"]:
        out.append({"type": "REVIEW_DECLINED_PAYMENTS", "status": "DRAFT", "executes": False, "count": o["payments_declined"], "route_id": "orders_list", "params": {"status": "PAYMENT_FAILED"},
                    "text": f"{o['payments_declined']} paiement(s) refusé(s) sur la période : vérifier les commandes concernées et décider d'une relance du client (aucun message n'est envoyé)."})
    r = sec.get("repairs")
    if r and r["blocked_count"]:
        out.append({"type": "UNBLOCK_REPAIRS", "status": "DRAFT", "executes": False, "count": r["blocked_count"], "route_id": "repairs_list", "params": {},
                    "text": f"{r['blocked_count']} dossier(s) de réparation bloqué(s) ({r['blocked_definition']}) : examiner les plus anciens ({', '.join(b['ref'] for b in r['blocked'][:3])})."})
    l = sec.get("low_stock")
    if l and l["lines_below_threshold"]:
        top = l["items"][:3]
        out.append({"type": "REPLENISHMENT_PROPOSAL", "status": "DRAFT", "executes": False, "count": l["lines_below_threshold"], "route_id": "logistics", "params": {},
                    "text": f"{l['lines_below_threshold']} ligne(s) sous le seuil : intention d'achat à valider (ex. produit {top[0]['product_id']} : {top[0]['suggested_reorder_quantity']} unité(s) suggérée(s)). "
                            "Ce n'est PAS un stock reçu : aucune quantité physique n'est créée avant une réception réelle."})
    return out

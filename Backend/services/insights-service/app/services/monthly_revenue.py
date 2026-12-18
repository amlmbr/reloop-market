"""Chiffre d'affaires MENSUEL : somme des jours du mois pris dans les rapports hebdomadaires COURANTS (mêmes définitions, aucun second calcul). Les jours sans rapport sont dits, jamais
comptés comme des zéros. Fonctions pures, testées par tests/test_monthly_revenue.py."""
from __future__ import annotations

import calendar
import csv
import io
import re
from datetime import date, timedelta
from typing import Any

MONTH = re.compile(r"^(\d{4})-(0[1-9]|1[0-2])$")
FIELDS = ("gross_cents", "refund_cents", "net_cash_cents", "paid_orders")


def bounds(month: str) -> tuple[date, date]:
    m = MONTH.match(month or "")
    if not m:
        raise ValueError("mois attendu au format AAAA-MM")
    year, number = int(m.group(1)), int(m.group(2))
    return date(year, number, 1), date(year, number, calendar.monthrange(year, number)[1])


def aggregate(month: str, reports: list[dict[str, Any]]) -> dict:
    """`reports` : rapports hebdomadaires courants {week_label, revision, id, currency, detail: {daily: [...]}}."""
    first, last = bounds(month)
    days: dict[str, dict] = {}
    weeks = []
    currencies = set()
    for r in reports:
        used = [d for d in (r["detail"] or {}).get("daily", []) if first.isoformat() <= d["day"] <= last.isoformat()]
        if not used:
            continue
        currencies.add(r["currency"])
        weeks.append({"report_id": r["id"], "week_label": r["week_label"], "revision": r["revision"]})
        for d in used:
            days[d["day"]] = {"day": d["day"], **{f: int(d.get(f) or 0) for f in FIELDS}}
    missing = [(first + timedelta(days=i)).isoformat() for i in range((last - first).days + 1) if (first + timedelta(days=i)).isoformat() not in days]
    covered = [days[k] for k in sorted(days)]
    totals = {f: sum(d[f] for d in covered) for f in FIELDS}
    return {"month": month, "currency": sorted(currencies)[0] if len(currencies) == 1 else ("EUR" if not currencies else "MIXTE"), "days_in_month": (last - first).days + 1,
            "days_covered": len(covered), "complete": not missing, "missing_days": missing,
            "gross_paid_cents": totals["gross_cents"] if covered else None, "refunds_cents": totals["refund_cents"] if covered else None,
            "net_cash_cents": totals["net_cash_cents"] if covered else None, "paid_orders": totals["paid_orders"] if covered else None,
            "days": covered, "weeks": sorted(weeks, key=lambda w: w["week_label"])}


def to_csv(summary: dict) -> str:
    out = io.StringIO()
    w = csv.writer(out, delimiter=";", lineterminator="\r\n")
    w.writerow(["jour", "brut_centimes", "rembourse_centimes", "net_centimes", "commandes_payees"])
    for d in summary["days"]:
        w.writerow([d["day"], d["gross_cents"], d["refund_cents"], d["net_cash_cents"], d["paid_orders"]])
    for day in summary["missing_days"]:
        w.writerow([day, "", "", "", ""])          # jour sans rapport : vide, pas zéro
    return out.getvalue()

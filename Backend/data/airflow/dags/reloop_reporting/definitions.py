"""Conventions financières du rapport hebdomadaire et assemblage des chiffres (Python pur : testable sans Spark ni Airflow). Décision : ADR-035.

Le job Spark agrège les événements en petites tables (par jour, par moyen de paiement, compteurs de qualité) ; ce module en tire le rapport. Aucun total financier ne vient d'un
modèle de langage : tout est calculé ici et par Spark, à partir des montants HISTORIQUES des événements (jamais le prix courant du catalogue).

CONVENTIONS (toutes rappelées dans le rapport lui-même) :
  * Montants en centimes, tels qu'enregistrés dans les événements `order.created`, `payment.succeeded` et `payment.refunded` ; devise lue dans l'événement.
  * CA PAYÉ BRUT       = somme des paiements CONFIRMÉS dont la date de confirmation tombe dans la semaine (heure de Paris).
  * REMBOURSEMENTS     = somme des remboursements CONFIRMÉS dont la date de confirmation tombe dans la semaine (rattachés à leur date, pas à celle du paiement d'origine).
  * ENCAISSEMENTS NETS = brut - remboursements.
  * VENTES DE LA SEMAINE = total des commandes CRÉÉES dans la semaine et payées à la date du calcul. Ventes et encaissements nets diffèrent légitimement : commandes
    payées la semaine suivante, paiements de commandes plus anciennes, remboursements.
  * Tentatives refusées, doublons (même paiement, même remboursement) et événements synthétiques de recette sont EXCLUS ; chacun est compté et déclaré.
  * Le modèle de commande ne porte NI taxe NI frais de livraison : les montants sont des totaux de commande, HT/TTC n'est pas distinguable et ne l'est pas inventé.
  * Aucune conversion de devise : une devise autre que la principale est listée à part, jamais additionnée.
"""
from __future__ import annotations

import hashlib
import json
from typing import Any

CALC_VERSION = "weekly-revenue/1"
PRIMARY_CURRENCY = "EUR"

CONVENTIONS = {
    "amounts": "centimes, tels qu'enregistrés dans les événements (montants historiques, jamais le prix courant du catalogue)",
    "gross_paid": "paiements confirmés dont la date de confirmation tombe dans la semaine (heure de Paris)",
    "refunds": "remboursements confirmés dont la date de confirmation tombe dans la semaine (rattachés à leur propre date)",
    "net_cash": "brut moins remboursements",
    "sales": "commandes créées dans la semaine et payées à la date du calcul",
    "excluded": "tentatives refusées, doublons (même paiement ou même remboursement), événements synthétiques de recette",
    "tax_and_delivery": "le modèle de commande ne contient ni taxe ni frais de livraison : HT/TTC non distinguable, rien n'est inventé",
    "currency": "aucune conversion : une devise autre que la principale est listée à part, jamais additionnée",
    "money_mode": "tous les paiements du jeu de données sont SIMULÉS ou en mode test : aucun encaissement réel",
    "matching": "un paiement est rattaché à sa commande par une identification DURABLE d'abord (même identifiant de corrélation de requête et même numéro de commande ; un remboursement par l'identifiant de son paiement), à défaut par une règle de date (création la plus récente du même numéro avant le paiement) ; chaque méthode est comptée, aucun paiement n'est exclu faute de rattachement",
}

HEADLINE_FIELDS = ("gross_paid_cents", "refunds_cents", "net_cash_cents", "sales_cents", "paid_orders", "created_orders", "declined_attempts")


def percent_change(current: int | None, previous: int | None) -> float | None:
    """Variation en % ; `None` (jamais une division par zéro, jamais un faux 0 %) quand la semaine précédente n'a aucun montant."""
    if current is None or previous is None or previous == 0:
        return None
    return round((current - previous) * 100.0 / previous, 2)


def compare(current: dict[str, Any], previous: dict[str, Any] | None) -> dict[str, Any]:
    if previous is None:
        return {"available": False, "reason": "aucune donnée pour la semaine précédente"}
    out: dict[str, Any] = {"available": True, "previous_week": previous["week_label"]}
    for field in ("gross_paid_cents", "refunds_cents", "net_cash_cents", "sales_cents", "paid_orders"):
        out[field] = {"previous": previous[field], "delta": current[field] - previous[field], "percent": percent_change(current[field], previous[field]),
                      "undefined_reason": "semaine précédente à zéro" if previous[field] == 0 else None}
    return out


def _primary_currency(metrics: dict[str, Any]) -> str:
    """Devise principale : EUR si elle porte des montants, sinon la plus utilisée ; les autres sont listées à part, jamais additionnées."""
    totals: dict[str, int] = {}
    for r in metrics["by_provider"]:
        totals[r["currency"]] = totals.get(r["currency"], 0) + r["gross_cents"] + r["refund_cents"]
    for r in metrics["sales"]:
        totals[r["currency"]] = totals.get(r["currency"], 0) + r["sales_cents"]
    if not totals or PRIMARY_CURRENCY in totals:
        return PRIMARY_CURRENCY
    return max(totals, key=totals.get)


def _by_currency(rows: list[dict[str, Any]], currency: str, field: str) -> int:
    return sum(int(r[field]) for r in rows if r["currency"] == currency)


def assemble(period_label: str, local_days: list[str], metrics: dict[str, Any], previous: dict[str, Any] | None = None) -> dict[str, Any]:
    """Construit le rapport à partir des agrégats Spark (tous ventilés par devise). `metrics` :
         by_provider : [{currency, provider, gross_cents, gross_count, refund_cents, refund_count}]
         by_day      : [{day, currency, gross_cents, refund_cents, paid_orders}]
         sales       : [{currency, sales_cents}]            paid_orders : [{currency, n}]        created_orders : [{currency, n}]
         declined    : [{currency, n}]                       quality : {...}                      pilotage : {...}
       Retourne le dictionnaire du rapport (champs de l'en-tête + détail)."""
    rows = metrics["by_provider"]
    currency = _primary_currency(metrics)
    main = [r for r in rows if r["currency"] == currency]
    gross = sum(r["gross_cents"] for r in main)
    refunds = sum(r["refund_cents"] for r in main)
    paid_orders = _by_currency(metrics["paid_orders"], currency, "n")
    other_codes = sorted({r["currency"] for r in rows} | {r["currency"] for r in metrics["sales"]} - {currency})
    other_codes = [c for c in other_codes if c != currency]
    other_currencies = [{"currency": c, "gross_cents": _by_currency([r for r in rows], c, "gross_cents"), "refund_cents": _by_currency(rows, c, "refund_cents"),
                         "sales_cents": _by_currency(metrics["sales"], c, "sales_cents")} for c in other_codes]
    daily = {d: {"day": d, "gross_cents": 0, "refund_cents": 0, "net_cash_cents": 0, "paid_orders": 0} for d in local_days}
    for r in metrics["by_day"]:
        if r["currency"] != currency or r["day"] not in daily:
            continue
        slot = daily[r["day"]]
        slot["gross_cents"] += r["gross_cents"]
        slot["refund_cents"] += r["refund_cents"]
        slot["paid_orders"] += int(r["paid_orders"])
    for slot in daily.values():
        slot["net_cash_cents"] = slot["gross_cents"] - slot["refund_cents"]

    report: dict[str, Any] = {
        "week_label": period_label,
        "currency": currency,
        "gross_paid_cents": gross,
        "refunds_cents": refunds,
        "net_cash_cents": gross - refunds,
        "sales_cents": _by_currency(metrics["sales"], currency, "sales_cents"),
        "paid_orders": paid_orders,
        "created_orders": _by_currency(metrics["created_orders"], currency, "n"),
        "avg_basket_cents": (gross // paid_orders) if paid_orders else None,
        "declined_attempts": _by_currency(metrics["declined"], currency, "n"),
    }
    anomalies = []
    q = metrics["quality"]
    if other_currencies:
        anomalies.append({"code": "MIXED_CURRENCY", "message": f"devises autres que {currency} présentes et non converties : {', '.join(o['currency'] for o in other_currencies)}"})
    for code, label in (("orphan_payments", "paiements confirmés sans événement de création de commande"),
                        ("refunds_without_payment", "remboursements sans paiement confirmé correspondant"),
                        ("amount_mismatch", "paiements dont le montant diffère du total de la commande"),
                        ("over_refunded_orders", "commandes remboursées au-delà de leur paiement")):
        if q.get(code, 0):
            anomalies.append({"code": code.upper(), "message": f"{q[code]} {label}", "count": int(q[code])})
    report["detail"] = {
        "week_label": period_label,
        "conventions": CONVENTIONS,
        "daily": [daily[d] for d in local_days],
        "providers": [{"provider": r["provider"], "gross_cents": r["gross_cents"], "gross_count": r["gross_count"], "refund_cents": r["refund_cents"],
                       "refund_count": r["refund_count"]} for r in sorted(main, key=lambda r: r["provider"])],
        "other_currencies": other_currencies,
        "quality": {
            "duplicates_removed": {"payments": int(q.get("duplicate_payments", 0)), "refunds": int(q.get("duplicate_refunds", 0))},
            "late_events": int(q.get("late_events", 0)),
            "quarantined_events": int(q.get("quarantined_events", 0)),
            "synthetic_excluded": int(q.get("synthetic_excluded", 0)),
            "matching": q.get("matching") or {"payments": {"correlation": 0, "date_rule": 0, "none": 0}, "refunds": {"payment_id": 0, "date_rule": 0, "none": 0}},
            "anomalies": anomalies,
        },
        "pilotage": metrics["pilotage"],
        "limits": [
            "ventilation par secteur ou catégorie indisponible : les événements ne portent pas la catégorie du produit (elle est dans MongoDB, hors périmètre du pipeline)",
            "livraisons : aucun événement de livraison n'est publié sur Kafka, donc aucun indicateur de livraison dans ce rapport",
            "paiements simulés ou en mode test : les montants ne correspondent à aucun encaissement réel",
        ],
        "comparison": compare(report, previous),
    }
    report["fingerprint"] = fingerprint(report)
    return report


def fingerprint(report: dict[str, Any]) -> str:
    """Empreinte des CHIFFRES de la semaine. Exclut ce qui varie à chaque exécution sans que les données de la semaine changent : date du calcul, exécution, fraîcheur, instantané des alertes
    de stock (état du moment) et comparaison à la semaine précédente. Une relance sans changement de données donne la même empreinte : aucune révision, aucun e-mail."""
    d = report["detail"]
    pilotage = {k: v for k, v in d["pilotage"].items() if k != "snapshot"}
    material = {"headline": {k: report[k] for k in ("currency",) + HEADLINE_FIELDS + ("avg_basket_cents",)}, "daily": d["daily"], "providers": d["providers"],
                "other_currencies": d["other_currencies"], "quality": d["quality"], "pilotage": pilotage}
    return hashlib.sha256(json.dumps(material, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")).hexdigest()


def change_summary(old: dict[str, Any], new: dict[str, Any]) -> dict[str, Any]:
    """Écarts, champ par champ, entre la révision remplacée et la nouvelle (affichés dans l'e-mail de révision et dans le rapport)."""
    changes = {f: {"before": old[f], "after": new[f], "delta": new[f] - old[f]} for f in HEADLINE_FIELDS if old[f] != new[f]}
    return {"fields": changes, "previous_revision": old.get("revision")}

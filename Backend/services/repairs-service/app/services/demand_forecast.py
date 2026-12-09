"""Prévision de la demande (extension A8). Fonctions PURES : aucune entrée/sortie, testables seules.

Statistique transparente, pas de modèle d'apprentissage : demande hebdomadaire par catégorie (sorties de stock confirmées), lissage exponentiel
comparé à la moyenne des 4 dernières semaines ; la méthode qui fait le moins d'erreur sur l'historique est retenue, et le résultat le dit.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timedelta
from typing import Any

MIN_WEEKS_RELIABLE = 6               # en dessous, la prévision est affichée MAIS marquée « historique insuffisant »
ALPHAS = (0.2, 0.4, 0.6, 0.8)


# ---------------------------------------------------------------------------------------------------------------------------------
# A8 — prévision de la demande
# ---------------------------------------------------------------------------------------------------------------------------------
def week_start(d: date) -> date:
    return d - timedelta(days=d.weekday())


def weekly_demand(movements: list[dict], category_of: dict[int, str], today: date, weeks: int = 12) -> dict[str, list[int]]:
    """Quantités sorties (mouvements CONSUME) par semaine ISO complète et par catégorie ; la semaine en cours (incomplète) est exclue."""
    last_full = week_start(today) - timedelta(days=7)
    first = last_full - timedelta(days=7 * (weeks - 1))
    n = weeks
    series: dict[str, list[int]] = defaultdict(lambda: [0] * n)
    for m in movements:
        if m.get("movement_type", m.get("movementType")) != "CONSUME":
            continue
        raw = m.get("occurred_at", m.get("occurredAt"))
        d = datetime.fromisoformat(str(raw).replace("Z", "+00:00")).date()
        ws = week_start(d)
        if ws < first or ws > last_full:
            continue
        cat = category_of.get(m.get("product_id", m.get("productId")))
        if cat:
            series[cat][(ws - first).days // 7] += abs(int(m.get("quantity_delta", m.get("quantityDelta", 0))))
    return dict(series)


def trim_leading_empty(series: list[int]) -> list[int]:
    """Retire les semaines AVANT le premier enregistrement (le système n'existait pas encore) : ce ne sont pas des semaines « sans demande »."""
    i = next((k for k, v in enumerate(series) if v), len(series))
    return series[i:]


def mean_last(series: list[int], k: int = 4) -> float:
    w = series[-k:]
    return sum(w) / len(w) if w else 0.0


def ses_forecast(series: list[int], alpha: float) -> float:
    level = float(series[0])
    for x in series[1:]:
        level = alpha * x + (1 - alpha) * level
    return level


def backtest(series: list[int]) -> dict[str, Any]:
    """Validation par origine glissante : pour chaque semaine t (à partir de la moitié de l'historique), prévoir t avec les semaines < t. Erreur = MAE."""
    start = max(3, len(series) // 2)
    if len(series) - start < 2:
        return {"folds": 0}
    base_err = [abs(mean_last(series[:t]) - series[t]) for t in range(start, len(series))]
    result: dict[str, Any] = {"folds": len(base_err), "mae_baseline": sum(base_err) / len(base_err), "alphas": {}}
    for a in ALPHAS:
        errs = [abs(ses_forecast(series[:t], a) - series[t]) for t in range(start, len(series))]
        result["alphas"][a] = sum(errs) / len(errs)
    result["best_alpha"] = min(result["alphas"], key=result["alphas"].get)
    result["mae_model"] = result["alphas"][result["best_alpha"]]
    return result


def forecast_category(series_full: list[int]) -> dict[str, Any]:
    series = trim_leading_empty(series_full)
    out: dict[str, Any] = {"weeks_observed": len(series), "history": series, "total_observed": sum(series)}
    if len(series) < 3:
        return {**out, "status": "INSUFFICIENT_HISTORY", "forecast_next_week": None, "method": None,
                "note": "moins de 3 semaines d'historique : aucune prévision n'est calculée (ni moyenne, ni modèle)"}
    bt = backtest(series)
    baseline = mean_last(series)
    out["baseline_forecast"] = round(baseline, 2)
    if bt["folds"] == 0:
        return {**out, "status": "INSUFFICIENT_HISTORY", "forecast_next_week": round(baseline, 2), "method": "moyenne des 4 dernières semaines",
                "note": "historique trop court pour comparer les méthodes : la moyenne récente est affichée seule"}
    model = ses_forecast(series, bt["best_alpha"])
    model_better = bt["mae_model"] < bt["mae_baseline"]
    gain = None if bt["mae_baseline"] == 0 else round(100 * (bt["mae_baseline"] - bt["mae_model"]) / bt["mae_baseline"], 1)
    out.update({"status": "OK" if len(series) >= MIN_WEEKS_RELIABLE else "INSUFFICIENT_HISTORY", "model_forecast": round(model, 2), "alpha": bt["best_alpha"],
                "mae_model": round(bt["mae_model"], 3), "mae_baseline": round(bt["mae_baseline"], 3), "backtest_folds": bt["folds"], "gain_vs_baseline_pct": gain,
                "method": "lissage exponentiel" if model_better else "moyenne des 4 dernières semaines",
                "forecast_next_week": round(model if model_better else baseline, 2)})
    out["note"] = ("le modèle fait moins d'erreur que la moyenne récente sur l'historique" if model_better
                   else "le modèle ne fait PAS mieux que la moyenne récente : c'est elle qui est retenue")
    if out["status"] != "OK":
        out["note"] += f" ; historique de {len(series)} semaines (< {MIN_WEEKS_RELIABLE}) : prévision indicative"
    return out


CAVEATS = [
    "Les prévisions sont calculées sur les SORTIES de stock confirmées (ventes) : une absence de vente pendant une rupture ne signifie pas une absence de besoin.",
    "Les demandes de réparation non satisfaites sont données à côté, par catégorie : elles complètent la lecture des ventes.",
    "Aucune saisonnalité n'est modélisée (historique trop court) ; les erreurs (MAE) sont mesurées sur le même historique, pas sur des données futures.",
]


def build_forecast(movements: list[dict], category_of: dict[int, str], unmet_by_category: dict[str, int], today: date, weeks: int = 12) -> dict[str, Any]:
    series = weekly_demand(movements, category_of, today, weeks)
    cats = sorted(set(category_of.values()))
    rows = []
    for cat in cats:
        f = forecast_category(series.get(cat, [0] * weeks))
        rows.append({"category": cat, "unmet_repair_requests": unmet_by_category.get(cat, 0), **f})
    return {"as_of": today.isoformat(), "unit": "pièces sorties par semaine", "weeks_window": weeks, "categories": rows, "caveats": CAVEATS}

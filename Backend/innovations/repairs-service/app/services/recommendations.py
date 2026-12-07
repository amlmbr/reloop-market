"""Aide à la décision (extensions A5 et A8) : plan d'achats sous budget et prévision de la demande. Fonctions PURES : aucune entrée/sortie, testables seules.

Principe : des règles et des statistiques TRANSPARENTES, pas de boîte noire. Chaque résultat expose ses critères, ses hypothèses et ses limites ;
une prévision n'est proposée que comparée à une méthode simple (moyenne récente) et dit laquelle des deux a le moins d'erreur sur l'historique.

A5 — plan d'achats : parmi les demandes de réparation NON satisfaites par le stock actuel, choisir les références à acheter pour en débloquer le plus
     (pondérées par l'ancienneté) sans dépasser le budget. Une demande n'est comptée que si sa pièce est ENTIÈREMENT couverte.
A8 — prévision : demande hebdomadaire par catégorie (sorties de stock confirmées), lissage exponentiel comparé à la moyenne des 4 dernières semaines.
"""
from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

from .matching import normalize

MAX_BUDGET_CENTS = 200_000_00        # borne de calcul : 200 000 € (la programmation dynamique est en euros entiers)
AGE_CAP_DAYS = 30                    # l'ancienneté d'une demande compte jusqu'à 30 jours
BASE_VALUE = 100                     # valeur d'un dossier débloqué ; + 1 point par jour d'attente (≤ 30)
MIN_WEEKS_RELIABLE = 6               # en dessous, la prévision est affichée MAIS marquée « historique insuffisant »
ALPHAS = (0.2, 0.4, 0.6, 0.8)

HYPOTHESES = [
    "Le coût d'achat n'est pas connu : il est ESTIMÉ à partir du prix catalogue (aucune API d'offres fournisseurs n'est branchée). Les montants sont des ordres de grandeur.",
    "Une demande de réparation porte sur UNE pièce : elle est « couverte » dès qu'un exemplaire compatible est acheté (le modèle ne gère pas encore plusieurs pièces par dossier).",
    "Le stock actuel est attribué aux demandes de la plus ancienne à la plus récente ; seules les demandes restantes entrent dans le plan.",
    "Une compatibilité non validée est comptée mais signalée : elle doit être vérifiée avant l'achat.",
]


# ---------------------------------------------------------------------------------------------------------------------------------
# A5 — plan d'achats
# ---------------------------------------------------------------------------------------------------------------------------------
@dataclass
class Demand:
    id: str
    equipment_model: str
    category: str | None
    budget_cents: int | None
    created_at: datetime
    label: str = ""
    additional_categories: tuple[str, ...] = ()      # pièces COMPLÉMENTAIRES (A5 multi-pièces) en plus de `category`


def _age_days(d: Demand, now: datetime) -> int:
    return max(0, (now - d.created_at).days)


def _candidates(d: Demand, products: list[dict]) -> list[dict]:
    """Références compatibles (validées ou documentées), de la bonne catégorie, dans le budget de la demande."""
    out = []
    model = normalize(d.equipment_model)
    for p in products:
        compat = [c for c in p.get("compatibility", []) if normalize(c["equipmentModel"]) == model]
        if not compat:
            continue
        if d.category and p["category"] != d.category:
            continue
        if d.budget_cents is not None and p["priceCents"] > d.budget_cents:
            continue
        out.append({"product": p, "validated": any(c.get("validated") for c in compat)})
    return out


def infer_category(d: Demand, products: list[dict]) -> str | None:
    """Catégorie d'une demande : celle qui est indiquée ; sinon celle de la SEULE catégorie représentée parmi les références compatibles (sinon inconnue : on n'invente rien)."""
    if d.category:
        return d.category
    cats = {c["product"]["category"] for c in _candidates(d, products)}
    return next(iter(cats)) if len(cats) == 1 else None


def allocate_stock(demands: list[Demand], products: list[dict], available: dict[int, int]) -> tuple[list[Demand], list[dict]]:
    """Attribue le stock certifié actuel aux demandes (plus ancienne d'abord). Renvoie (demandes restantes, demandes servies par le stock)."""
    left = dict(available)
    remaining, served = [], []
    for d in sorted(demands, key=lambda x: x.created_at):
        hit = next((c for c in sorted(_candidates(d, products), key=lambda c: (not c["validated"], c["product"]["priceCents"]))
                    if left.get(c["product"]["productId"], 0) > 0), None)
        if hit:
            left[hit["product"]["productId"]] -= 1
            served.append({"demand_id": d.id, "product_id": hit["product"]["productId"], "sku": hit["product"]["sku"]})
        else:
            remaining.append(d)
    return remaining, served


def plan_purchases(demands: list[Demand], products: list[dict], available: dict[int, int], budget_cents: int, now: datetime, cost_ratio: float = 1.0) -> dict[str, Any]:
    """Plan d'achats optimal (sac à dos exact) : maximise la valeur des dossiers débloqués sous le budget. Voir le module pour les hypothèses."""
    budget_cents = max(0, min(budget_cents, MAX_BUDGET_CENTS))
    remaining, served = allocate_stock(demands, products, available)

    options: list[dict] = []     # une option = (demande, référence la moins chère, de préférence validée)
    uncoverable: list[dict] = []
    for d in remaining:
        cands = _candidates(d, products)
        if not cands:
            why = "aucune référence du catalogue n'est compatible avec ce modèle" if d.category is None else f"aucune référence « {d.category} » compatible avec ce modèle dans le budget du dossier"
            uncoverable.append({"demand_id": d.id, "equipment_model": d.equipment_model, "reason": why})
            continue
        best = min(cands, key=lambda c: (not c["validated"], c["product"]["priceCents"], c["product"]["productId"]))
        cost = math.ceil(best["product"]["priceCents"] * cost_ratio)
        options.append({"demand": d, "cand": best, "cost": cost, "value": BASE_VALUE + min(_age_days(d, now), AGE_CAP_DAYS)})

    # sac à dos 0/1 exact, en euros entiers (coût arrondi à l'euro supérieur)
    cap = budget_cents // 100
    w = [math.ceil(o["cost"] / 100) for o in options]
    best_v = [[0] * (cap + 1) for _ in range(len(options) + 1)]
    for i, o in enumerate(options, 1):
        for c in range(cap + 1):
            best_v[i][c] = best_v[i - 1][c]
            if w[i - 1] <= c:
                best_v[i][c] = max(best_v[i][c], best_v[i - 1][c - w[i - 1]] + o["value"])
    chosen, c = [], cap
    for i in range(len(options), 0, -1):
        if best_v[i][c] != best_v[i - 1][c]:
            chosen.append(options[i - 1])
            c -= w[i - 1]
    chosen_ids = {o["demand"].id for o in chosen}

    by_product: dict[int, dict] = {}
    for o in chosen:
        p = o["cand"]["product"]
        g = by_product.setdefault(p["productId"], {"product_id": p["productId"], "sku": p["sku"], "name": p["name"], "category": p["category"], "unit_cost_cents": o["cost"],
                                                   "quantity": 0, "total_cents": 0, "compatibility_validated": o["cand"]["validated"], "covers": []})
        g["quantity"] += 1
        g["total_cents"] += o["cost"]
        g["covers"].append({"demand_id": o["demand"].id, "equipment_model": o["demand"].equipment_model, "waiting_days": _age_days(o["demand"], now), "label": o["demand"].label})
    lines = sorted(by_product.values(), key=lambda g: (-g["quantity"], g["product_id"]))
    for g in lines:
        g["explanation"] = (f"{g['quantity']} × {g['name']} : débloque {g['quantity']} dossier(s) en attente"
                            + ("" if g["compatibility_validated"] else " — compatibilité NON validée : à vérifier avant achat"))
    spent = sum(g["total_cents"] for g in lines)
    unfunded = [{"demand_id": o["demand"].id, "equipment_model": o["demand"].equipment_model, "estimated_cost_cents": o["cost"], "sku": o["cand"]["product"]["sku"],
                 "reason": "budget insuffisant pour l'ajouter au plan"} for o in options if o["demand"].id not in chosen_ids]
    return {
        "budget_cents": budget_cents, "estimated_total_cents": spent, "budget_left_cents": budget_cents - spent,
        "requests_considered": len(demands), "served_by_current_stock": served,
        "requests_unblocked": len(chosen_ids), "lines": lines, "unfunded": unfunded, "uncoverable": uncoverable,
        "unvalidated_compatibility_lines": sum(1 for g in lines if not g["compatibility_validated"]),
        "method": "sac à dos exact : valeur d'un dossier = 100 + jours d'attente (≤ 30) ; coût = prix catalogue (estimation)",
        "hypotheses": HYPOTHESES,
    }


MULTIPART_HYPOTHESES = [
    "Chaque catégorie nécessaire (principale + complémentaires) est couverte par UNE référence : la moins chère, de préférence à compatibilité validée. Un dossier n'est compté que si TOUTES ses pièces sont couvertes (stock + achat).",
    "Le stock certifié actuel est partagé entre les dossiers sans double attribution ; seules les pièces manquantes sont achetées. Un dossier entièrement couvert par le stock n'ajoute aucun achat.",
    "Le budget d'un dossier (s'il est indiqué) est comparé au COÛT TOTAL de ses pièces ; les offres fournisseurs ne sont pas connues : coût = prix catalogue × ratio, sans quantité maximale ni expiration.",
    "La correspondance automatique et la réservation restent limitées à la pièce principale : les pièces complémentaires n'alimentent que ce plan d'achats.",
]


def plan_purchases_multipart(demands: list[Demand], products: list[dict], available: dict[int, int], budget_cents: int, now: datetime, cost_ratio: float = 1.0) -> dict[str, Any]:
    """Plan d'achats EXACT pour des dossiers à une ou plusieurs pièces (extension A5, `multipart.allocate`) ; même forme de réponse que `plan_purchases` (+ `multipart`, `dossiers`)."""
    from .multipart import Dossier, Offer, allocate   # import local : module pur, aucune dépendance circulaire

    budget_cents = max(0, min(budget_cents, MAX_BUDGET_CENTS))
    by_id = {p["productId"]: p for p in products}
    dossiers: list[Dossier] = []
    needs_detail: dict[str, list[dict]] = {}
    uncoverable: list[dict] = []
    offers: dict[int, Offer] = {}
    demand_of = {d.id: d for d in demands}
    for d in sorted(demands, key=lambda x: x.id):
        cats = ([d.category] if d.category else [None]) + list(d.additional_categories)
        picks: list[dict] = []
        reason = None
        for cat in cats:
            probe = Demand(id=d.id, equipment_model=d.equipment_model, category=cat, budget_cents=None, created_at=d.created_at, label=d.label)
            cands = _candidates(probe, products)
            if not cands:
                reason = ("aucune référence du catalogue n'est compatible avec ce modèle" if cat is None
                          else f"aucune référence « {cat} » compatible avec ce modèle")
                break
            best = min(cands, key=lambda c: (not c["validated"], c["product"]["priceCents"], c["product"]["productId"]))
            picks.append({"category": cat, "product": best["product"], "validated": best["validated"]})
        if reason is None and len({p["product"]["productId"] for p in picks}) != len(picks):
            reason = "deux catégories du dossier se rabattent sur la même référence : dossier non planifiable automatiquement"
        if reason is None and d.budget_cents is not None:
            total = sum(math.ceil(p["product"]["priceCents"] * cost_ratio) for p in picks)
            if total > d.budget_cents:
                reason = f"coût total estimé des pièces ({total} c) supérieur au budget du dossier ({d.budget_cents} c)"
        if reason:
            uncoverable.append({"demand_id": d.id, "equipment_model": d.equipment_model, "reason": reason})
            continue
        for p in picks:
            offers[p["product"]["productId"]] = Offer(math.ceil(p["product"]["priceCents"] * cost_ratio))
        dossiers.append(Dossier(d.id, {p["product"]["productId"]: 1 for p in picks}, BASE_VALUE + min(_age_days(d, now), AGE_CAP_DAYS)))
        needs_detail[d.id] = [{"category": p["category"], "product_id": p["product"]["productId"], "sku": p["product"]["sku"], "compatibility_validated": p["validated"]} for p in picks]

    res = allocate(dossiers, dict(available), offers, budget_cents, now)
    chosen = set(res["chosen"])
    served, lines_map, unblocked = [], {}, 0
    for did in sorted(chosen):
        alloc = res["allocation"][did]
        d = demand_of[did]
        if not any(a["to_buy"] > 0 for a in alloc.values()):
            first = needs_detail[did][0]
            served.append({"demand_id": did, "product_id": first["product_id"], "sku": first["sku"], "product_ids": sorted(alloc), "skus": [n["sku"] for n in needs_detail[did]]})
            continue
        unblocked += 1
        for nd in needs_detail[did]:
            pid = nd["product_id"]
            a = alloc[pid]
            if a["to_buy"] <= 0:
                continue
            p = by_id[pid]
            g = lines_map.setdefault(pid, {"product_id": pid, "sku": p["sku"], "name": p["name"], "category": p["category"], "unit_cost_cents": offers[pid].unit_cost_cents, "quantity": 0,
                                           "total_cents": 0, "compatibility_validated": nd["compatibility_validated"], "covers": []})
            g["quantity"] += a["to_buy"]
            g["total_cents"] += a["to_buy"] * offers[pid].unit_cost_cents
            g["covers"].append({"demand_id": did, "equipment_model": d.equipment_model, "waiting_days": _age_days(d, now), "label": d.label, "part_category": nd["category"]})
    lines = sorted(lines_map.values(), key=lambda g: (-g["quantity"], g["product_id"]))
    for g in lines:
        g["explanation"] = (f"{g['quantity']} × {g['name']} : pièce nécessaire à {len(g['covers'])} dossier(s)" + ("" if g["compatibility_validated"] else " — compatibilité NON validée : à vérifier avant achat"))
    spent = sum(g["total_cents"] for g in lines)
    assert spent == res["cost_cents"], "incohérence de coût entre l'allocation et les lignes"
    def parts_view(did: str) -> list[dict]:
        """Pièces du dossier AVEC leur couverture : `STOCK` (déjà couverte par un exemplaire certifié : identifiable, mais jamais une ligne d'achat), `PURCHASE` (à acheter : figure dans `lines`),
        `None` (dossier non retenu : rien n'est attribué)."""
        alloc = res["allocation"].get(did)
        out = []
        for nd in needs_detail.get(did, []):
            a = alloc.get(nd["product_id"]) if alloc else None
            out.append({**nd, "unit_cost_cents": offers[nd["product_id"]].unit_cost_cents, "coverage": None if a is None else ("PURCHASE" if a["to_buy"] > 0 else "STOCK"),
                        "from_stock": a["from_stock"] if a else 0, "to_buy": a["to_buy"] if a else 0})
        return out

    dossiers_out = [{"demand_id": d.id, "equipment_model": d.equipment_model, "parts": parts_view(d.id), "status": "FUNDED" if d.id in chosen else "UNFUNDED" if d.id in needs_detail else "UNCOVERABLE"}
                    for d in sorted(demands, key=lambda x: x.id)]
    unfunded = [{"demand_id": did, "equipment_model": demand_of[did].equipment_model, "reason": why,
                 "estimated_cost_cents": sum(offers[n["product_id"]].unit_cost_cents for n in needs_detail[did]), "sku": ", ".join(n["sku"] for n in needs_detail[did])}
                for did, why in res["unfunded"].items() if did in needs_detail]
    return {
        "budget_cents": budget_cents, "estimated_total_cents": spent, "budget_left_cents": budget_cents - spent, "requests_considered": len(demands),
        "served_by_current_stock": served, "requests_unblocked": unblocked, "lines": lines, "unfunded": unfunded, "uncoverable": uncoverable,
        "unvalidated_compatibility_lines": sum(1 for g in lines if not g["compatibility_validated"]),
        "method": f"allocation exacte multi-pièces ({res['method']}) : valeur d'un dossier = 100 + jours d'attente (≤ 30) ; un dossier n'est compté que si toutes ses pièces sont couvertes ; coût = prix catalogue (estimation)",
        "hypotheses": MULTIPART_HYPOTHESES, "multipart": True, "dossiers": dossiers_out,
        "baseline_greedy_value": res["baseline_greedy_value"], "optimal_value": res["value"],
    }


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

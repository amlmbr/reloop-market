"""Plan d'achats sous budget (extension A5). Fonctions PURES : aucune entrée/sortie, testables seules. Optimisation exacte, pas de modèle appris.

Parmi les demandes de réparation NON satisfaites par le stock actuel, choisir les références à acheter pour en débloquer le plus (pondérées par
l'ancienneté) sans dépasser le budget. Une demande n'est comptée que si sa pièce est ENTIÈREMENT couverte.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from .matching import normalize

MAX_BUDGET_CENTS = 200_000_00        # borne de calcul : 200 000 € (la programmation dynamique est en euros entiers)
AGE_CAP_DAYS = 30                    # l'ancienneté d'une demande compte jusqu'à 30 jours
BASE_VALUE = 100                     # valeur d'un dossier débloqué ; + 1 point par jour d'attente (≤ 30)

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

"""Allocation d'achats MULTI-PIÈCES (extension A5) : un dossier peut exiger plusieurs références ; il n'est compté QUE si toutes sont couvertes (stock + achat).

Fonctions PURES, déterministes, sans entrée-sortie. Statut honnête : la logique est implémentée et testée seule (Backend/innovations/repairs-service/tests/unit/test_multipart.py) ;
elle n'est PAS branchée à l'API ni à l'interface, car le modèle de données actuel (une demande de réparation = une pièce) ne permet pas encore de saisir un dossier à plusieurs
références. Le plan d'achats exposé aujourd'hui (`recommendations.plan_purchases`) reste celui d'une pièce par dossier.

Modèle :
  * `Dossier(id, needs={product_id: quantité}, value)` : valeur = intérêt de le débloquer (ancienneté, priorité…) ;
  * `stock[product_id]` : exemplaires CERTIFIÉS DISPONIBLES (déjà nets des réservations) ; partagés entre dossiers ;
  * `offers[product_id] = Offer(unit_cost_cents, max_qty, expires_at)` : offre d'achat connue ; absente ou expirée => on ne peut pas acheter cette référence ;
  * budget en centimes. Sous-ensemble de dossiers choisi pour MAXIMISER la valeur sans dépasser le budget ; à valeur égale, coût minimal, puis ordre d'identifiant (reproductible).
Aucune unité n'est comptée dans deux dossiers : les besoins du sous-ensemble sont SOMMÉS avant de comparer au stock et aux offres.
Exact par recherche avec élagage (jusqu'à `MAX_EXACT` dossiers) ; au-delà, repli glouton signalé (`method="greedy"`).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

MAX_EXACT = 22


@dataclass(frozen=True)
class Dossier:
    id: str
    needs: dict[int, int]            # product_id -> quantité (>= 1)
    value: int = 100


@dataclass(frozen=True)
class Offer:
    unit_cost_cents: int
    max_qty: int | None = None       # quantité maximale proposée (None = illimitée)
    expires_at: datetime | None = None


def _usable(o: Offer | None, now: datetime) -> bool:
    return o is not None and (o.expires_at is None or o.expires_at > now)


def evaluate(subset: list[Dossier], stock: dict[int, int], offers: dict[int, Offer], now: datetime) -> tuple[bool, int, dict[int, int], str | None]:
    """(faisable, coût en centimes, achats par référence, motif d'infaisabilité) pour ce sous-ensemble pris ENSEMBLE (stock partagé)."""
    need: dict[int, int] = {}
    for d in subset:
        for pid, q in d.needs.items():
            need[pid] = need.get(pid, 0) + q
    buy: dict[int, int] = {}
    cost = 0
    for pid, q in sorted(need.items()):
        missing = max(0, q - stock.get(pid, 0))
        if missing == 0:
            continue
        o = offers.get(pid)
        if o is None:
            return False, 0, {}, f"aucune offre pour la référence {pid}"
        if not _usable(o, now):
            return False, 0, {}, f"offre expirée pour la référence {pid}"
        if o.max_qty is not None and missing > o.max_qty:
            return False, 0, {}, f"quantité limitée pour la référence {pid} ({o.max_qty} proposée(s), {missing} nécessaire(s))"
        buy[pid] = missing
        cost += missing * o.unit_cost_cents
    return True, cost, buy, None


def allocate(dossiers: list[Dossier], stock: dict[int, int], offers: dict[int, Offer], budget_cents: int, now: datetime) -> dict[str, Any]:
    ds = sorted(dossiers, key=lambda d: d.id)
    # dossiers jamais réalisables même seuls (offre absente/expirée/limitée) : écartés avec motif, ils ne participent pas à la recherche
    alone: dict[str, str] = {}
    candidates: list[Dossier] = []
    for d in ds:
        ok, cost, _, why = evaluate([d], stock, offers, now)
        if not ok:
            alone[d.id] = why or "infaisable"
        elif cost > budget_cents:
            alone[d.id] = f"coût {cost} c > budget {budget_cents} c"
        else:
            candidates.append(d)

    best: tuple[int, int, tuple[str, ...]] = (-1, 0, ())        # (valeur, -coût, ids) comparé lexicographiquement
    best_set: list[Dossier] = []
    method = "exact" if len(candidates) <= MAX_EXACT else "greedy"

    if method == "exact":
        suffix = [0] * (len(candidates) + 1)
        for i in range(len(candidates) - 1, -1, -1):
            suffix[i] = suffix[i + 1] + candidates[i].value

        def dfs(i: int, chosen: list[Dossier], value: int):
            nonlocal best, best_set
            ok, cost, _, _ = evaluate(chosen, stock, offers, now)
            if not ok or cost > budget_cents:
                return                                              # croissant : ajouter des dossiers ne réduit jamais le coût ni ne corrige une infaisabilité
            key = (value, -cost, tuple(sorted(d.id for d in chosen)))
            if (value, -cost) > best[:2] or ((value, -cost) == best[:2] and key[2] < best[2]):
                best, best_set = key, list(chosen)
            if i == len(candidates) or value + suffix[i] < best[0]:
                return
            dfs(i + 1, chosen + [candidates[i]], value + candidates[i].value)
            dfs(i + 1, chosen, value)

        dfs(0, [], 0)
    else:
        # repli glouton : valeur par centime de coût marginal, signalé dans la sortie
        chosen: list[Dossier] = []
        for d in sorted(candidates, key=lambda d: (-d.value / max(1, evaluate([d], stock, offers, now)[1] or 1), d.id)):
            ok, cost, _, _ = evaluate(chosen + [d], stock, offers, now)
            if ok and cost <= budget_cents:
                chosen.append(d)
        best_set = chosen

    ok, cost, buy, _ = evaluate(best_set, stock, offers, now)
    # attribution du stock aux dossiers retenus, du plus ancien identifiant au plus récent : jamais deux fois la même unité
    left = dict(stock)
    served: dict[str, dict[int, dict[str, int]]] = {}
    for d in sorted(best_set, key=lambda d: d.id):
        served[d.id] = {}
        for pid, q in d.needs.items():
            from_stock = min(q, left.get(pid, 0))
            left[pid] = left.get(pid, 0) - from_stock
            served[d.id][pid] = {"from_stock": from_stock, "to_buy": q - from_stock}
    chosen_ids = {d.id for d in best_set}
    greedy = _greedy_value(candidates, stock, offers, budget_cents, now)
    return {
        "method": method,
        "chosen": sorted(chosen_ids), "value": sum(d.value for d in best_set), "cost_cents": cost, "budget_cents": budget_cents, "budget_left_cents": budget_cents - cost,
        "purchases": [{"product_id": pid, "quantity": q, "unit_cost_cents": offers[pid].unit_cost_cents} for pid, q in sorted(buy.items())],
        "allocation": served,
        "unfunded": {d.id: alone.get(d.id, "budget insuffisant pour l'ensemble retenu") for d in ds if d.id not in chosen_ids},
        "baseline_greedy_value": greedy,
        "assumptions": ["coûts et offres fournis par l'appelant (aucune API fournisseur branchée)", "stock exprimé net des réservations", "un dossier n'est compté que si toutes ses références sont couvertes"],
    }


def _greedy_value(candidates: list[Dossier], stock: dict[int, int], offers: dict[int, Offer], budget: int, now: datetime) -> int:
    """Valeur obtenue par une baseline gloutonne (dossiers triés par valeur décroissante) : sert à mesurer le gain de la recherche exacte."""
    chosen: list[Dossier] = []
    for d in sorted(candidates, key=lambda d: (-d.value, d.id)):
        ok, cost, _, _ = evaluate(chosen + [d], stock, offers, now)
        if ok and cost <= budget:
            chosen.append(d)
    return sum(d.value for d in chosen)

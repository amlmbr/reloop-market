"""Recommandations de pièces (innovation A4, version V1 « contenu + règles »). Fonctions PURES : aucune entrée-sortie, tout est testable et rejouable.

Principe : ÉLIGIBILITÉ D'ABORD, classement ensuite. Une pièce qui n'est pas éligible n'est JAMAIS recommandée, quel que soit son score ; le score ne sert qu'à ordonner des pièces déjà éligibles.
Le score (0 à 1) est un indice de classement : ce n'est PAS une probabilité de compatibilité et il ne doit jamais être présenté comme telle.

Trois contextes (rails) :
  * `repair`   « Pour vos réparations » : pièces pour UN modèle d'équipement précis (celui d'une demande de réparation, ou saisi explicitement) ;
  * `workshop` « Pour votre atelier »   : pièces compatibles avec les modèles que cet utilisateur a déjà fait réparer (historique de SES demandes), pondérés par récence/fréquence ;
  * `similar`  « Similaires compatibles » : pièces de même catégorie qui partagent au moins un modèle compatible avec une pièce donnée.

Démarrage à froid : sans historique, `workshop` ne devine rien — il demande un besoin explicite (modèle ou catégorie) ; avec un besoin, il se comporte comme `repair`/catégorie.
Données NON utilisées (et pourquoi) : événements d'impression/clic/panier/favori — il n'existe pas de magasin d'événements dans cette version ; aucune recommandation collaborative (V2)
n'est affichée : l'historique des propositions acceptées est trop mince pour un apprentissage honnête, il ne sert ici que d'indice de popularité récente, borné.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Iterable

MODEL_VERSION = "rules-v1.0"
CONTEXTS = ("repair", "workshop", "similar")
MAX_LIMIT = 20
MAX_PER_CATEGORY = 2          # diversité : au plus 2 pièces de la même catégorie dans le haut du classement (rail atelier)
GRADE_POINTS = {"A": 0.20, "B": 0.10, "C": 0.0}

REASONS = {
    "COMPATIBLE_VALIDATED": "Compatibilité validée avec le modèle visé",
    "COMPATIBLE_DOCUMENTED": "Compatibilité documentée, non validée : à vérifier avant installation",
    "CATEGORY_MATCH": "Catégorie demandée",
    "CERTIFIED_STOCK": "Exemplaire contrôlé disponible",
    "GRADE_A": "Exemplaire de grade A",
    "GRADE_B": "Exemplaire de grade B",
    "WITHIN_BUDGET": "Dans le budget indiqué",
    "POPULAR_RECENT": "Souvent retenue récemment pour ce besoin",
    "FROM_HISTORY": "Compatible avec un modèle de vos demandes précédentes",
    "SIMILAR_MODELS": "Partage des modèles compatibles avec la pièce de référence",
    "EXPLICIT_NEED": "Répond au besoin que vous avez indiqué",
}


def norm(model: str) -> str:
    return " ".join(model.split()).casefold()


@dataclass(frozen=True)
class Need:
    """Besoin exprimé : modèle(s) visé(s) avec un poids (historique) ou un modèle explicite, catégorie et budget facultatifs."""
    models: dict[str, float] = field(default_factory=dict)      # modèle normalisé -> poids (1.0 pour un besoin explicite)
    category: str | None = None
    budget_cents: int | None = None
    from_history: bool = False
    explicit: bool = False


@dataclass
class Candidate:
    product: dict[str, Any]
    unit: dict[str, Any] | None               # meilleur exemplaire certifié en stock (None : aucun)
    compat: dict[str, Any] | None = None      # entrée de compatibilité retenue (la meilleure parmi les modèles visés)
    matched_model_weight: float = 0.0


def best_unit(units: Iterable[dict]) -> dict | None:
    """Meilleur exemplaire certifié en stock : grade le plus élevé, puis certification la plus ancienne, puis numéro de série (déterministe)."""
    ok = [u for u in units if u.get("status") == "IN_STOCK" and u.get("grade") in GRADE_POINTS]
    return min(ok, key=lambda u: (-GRADE_POINTS[u["grade"]], u.get("certified_at") or "", u.get("serial_number", ""))) if ok else None


def _compat_for(product: dict, need: Need) -> tuple[dict | None, float]:
    """Meilleure compatibilité (validée avant documentée, puis poids du modèle) entre la pièce et les modèles visés."""
    best, best_key = None, (-1, -1.0)
    for c in product.get("compatibility", []):
        w = need.models.get(norm(c["equipmentModel"]))
        if w is None:
            continue
        key = (1 if c.get("validated") else 0, w)
        if key > best_key:
            best, best_key = c, key
    return best, (best_key[1] if best else 0.0)


def check_eligibility(product: dict, unit: dict | None, need: Need) -> list[str]:
    """Codes de NON-éligibilité (liste vide = éligible). Règles éliminatoires, appliquées avant tout score."""
    out: list[str] = []
    if product.get("status") != "ACTIVE" or product.get("lifecycle") != "PUBLISHED":
        out.append("NOT_PUBLISHED_OR_INACTIVE")
    compat, _ = _compat_for(product, need)
    if need.models and compat is None:
        out.append("NOT_COMPATIBLE")                              # incompatibilité = éliminatoire pour une pièce de remplacement
    if need.category and product.get("category") != need.category:
        out.append("CATEGORY_MISMATCH")
    if unit is None:
        out.append("NO_CERTIFIED_STOCK")
    if need.budget_cents is not None and product.get("priceCents", 0) > need.budget_cents:
        out.append("OVER_BUDGET")
    return out


def popularity_signal(accepted_counts: dict[int, int]) -> dict[int, float]:
    """Indice 0..1 de popularité récente par produit (échelle logarithmique, borné) : jamais un facteur dominant (poids 0,15 au maximum)."""
    if not accepted_counts:
        return {}
    top = math.log1p(max(accepted_counts.values()))
    return {pid: (math.log1p(n) / top if top > 0 else 0.0) for pid, n in accepted_counts.items()}


def score_candidate(c: Candidate, need: Need, popularity: dict[int, float]) -> tuple[float, list[str]]:
    """Score de classement (0..1) et codes de raison, calculés à partir de faits vérifiables uniquement."""
    reasons: list[str] = []
    validated = bool(c.compat and c.compat.get("validated"))
    s = 0.50 if validated else 0.25
    reasons.append("COMPATIBLE_VALIDATED" if validated else "COMPATIBLE_DOCUMENTED")
    if need.models:
        s += 0.10 * min(1.0, c.matched_model_weight)             # poids du modèle (récence/fréquence) : 0 à 0,10
        if need.from_history:
            reasons.append("FROM_HISTORY")
        if need.explicit:
            reasons.append("EXPLICIT_NEED")
    if need.category and c.product.get("category") == need.category:
        s += 0.05
        reasons.append("CATEGORY_MATCH")
    if c.unit is not None:
        s += GRADE_POINTS[c.unit["grade"]]
        reasons.append("CERTIFIED_STOCK")
        if c.unit["grade"] in ("A", "B"):
            reasons.append("GRADE_" + c.unit["grade"])
    if need.budget_cents is not None:
        s += 0.05
        reasons.append("WITHIN_BUDGET")
    pop = popularity.get(c.product["productId"], 0.0)
    if pop > 0:
        s += 0.15 * pop
        if pop >= 0.5:
            reasons.append("POPULAR_RECENT")
    return round(min(s, 1.0), 4), reasons


def diversify(ranked: list[dict], limit: int, max_per_category: int = MAX_PER_CATEGORY) -> list[dict]:
    """Garde l'ordre du score mais limite le nombre de pièces d'une même catégorie dans le haut de la liste ; les pièces écartées pour diversité complètent à la fin si besoin."""
    head: list[dict] = []
    tail: list[dict] = []
    seen: dict[str, int] = {}
    for r in ranked:
        k = r["category"]
        if seen.get(k, 0) < max_per_category:
            head.append(r)
            seen[k] = seen.get(k, 0) + 1
        else:
            tail.append(r)
    return (head + tail)[:limit]


def recommend(context: str, need: Need, products: list[dict], units_by_product: dict[int, list[dict]], popularity: dict[int, float], limit: int = 10,
              now: datetime | None = None, *, reference: dict | None = None) -> dict[str, Any]:
    """Point d'entrée pur. `reference` : produit de référence pour `similar`. Retourne items classés, nombre d'écartés par motif et indications de démarrage à froid."""
    now = now or datetime.now(timezone.utc)
    limit = max(1, min(limit, MAX_LIMIT))
    base = {"model_version": MODEL_VERSION, "generated_at": now.isoformat(), "context": context,
            "score_note": "Indice de classement entre pièces déjà éligibles : ce n'est pas une probabilité de compatibilité."}

    if context == "similar":
        if reference is None:
            raise ValueError("`similar` exige un produit de référence")
        ref_models = {norm(c["equipmentModel"]) for c in reference.get("compatibility", [])}
        need = Need(models={m: 1.0 for m in ref_models}, category=reference.get("category"), budget_cents=None)
    elif context == "workshop" and not need.models and not need.category:
        return {**base, "items": [], "excluded": {}, "cold_start": True,
                "message": "Aucun historique de réparation ni besoin indiqué : précisez un modèle d'équipement ou une catégorie pour obtenir des pièces pertinentes."}
    elif context == "repair" and not need.models:
        raise ValueError("`repair` exige un modèle d'équipement")

    excluded: dict[str, int] = {}
    ranked: list[dict] = []
    for p in products:
        if context == "similar" and reference is not None and p["productId"] == reference["productId"]:
            continue
        unit = best_unit(units_by_product.get(p["productId"], []))
        if not need.models:                                      # besoin = catégorie seule (démarrage à froid explicite)
            compat, weight = None, 0.0
        else:
            compat, weight = _compat_for(p, need)
        problems = check_eligibility(p, unit, need)
        if problems:
            for code in problems:
                excluded[code] = excluded.get(code, 0) + 1
            continue
        cand = Candidate(p, unit, compat, weight)
        if not need.models:                                      # catégorie seule : pas de compatibilité à prouver -> score de contenu réduit, annoncé
            sc = 0.20 + GRADE_POINTS[unit["grade"]] + (0.05 if need.category else 0) + 0.15 * popularity.get(p["productId"], 0.0)
            rs = ["EXPLICIT_NEED", "CERTIFIED_STOCK"] + (["GRADE_" + unit["grade"]] if unit["grade"] in ("A", "B") else [])
            sc, reasons = round(min(sc, 1.0), 4), rs
        else:
            sc, reasons = score_candidate(cand, need, popularity)
        if context == "similar":
            shared = {norm(c["equipmentModel"]) for c in p.get("compatibility", [])} & need.models.keys()
            union = {norm(c["equipmentModel"]) for c in p.get("compatibility", [])} | need.models.keys()
            sc = round(min(1.0, sc * 0.5 + 0.5 * len(shared) / max(1, len(union))), 4)
            reasons = ["SIMILAR_MODELS"] + [r for r in reasons if r != "FROM_HISTORY"]
        ranked.append({"product_id": p["productId"], "sku": p.get("sku"), "name": p.get("name"), "category": p.get("category"), "price_cents": p.get("priceCents"),
                       "score": sc, "reason_codes": reasons, "reasons": [REASONS[r] for r in reasons],
                       "unit_grade": unit["grade"] if unit else None, "compatibility_validated": bool(compat and compat.get("validated")) if compat else None})
    ranked.sort(key=lambda r: (-r["score"], r["price_cents"] or 0, r["product_id"]))
    items = diversify(ranked, limit) if context in ("workshop", "similar") else ranked[:limit]
    return {**base, "items": items, "excluded": excluded, "cold_start": bool(not need.from_history and context == "workshop"),
            "limits": ["V1 contenu et règles : aucun apprentissage collaboratif (historique trop mince).", "Les événements d'impression, clic, panier et favori ne sont pas collectés dans cette version."]}


def history_need(models_by_recency: list[tuple[str, int]], now_rank_decay: float = 0.7, **kw: Any) -> Need:
    """Poids d'un modèle = somme de decay^rang sur ses occurrences, du plus récent (rang 0) au plus ancien, normalisée par le maximum (0..1)."""
    weights: dict[str, float] = {}
    for rank, (model, _) in enumerate(models_by_recency):
        weights[norm(model)] = weights.get(norm(model), 0.0) + now_rank_decay ** rank
    top = max(weights.values()) if weights else 1.0
    return Need(models={m: w / top for m, w in weights.items()}, from_history=True, **kw)

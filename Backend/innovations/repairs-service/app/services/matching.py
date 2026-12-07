"""Correspondance automatique EXPLIQUÉE entre une demande de réparation et des pièces reconditionnées (extension A3).

Règles déterministes, sans apprentissage : chaque proposition expose les critères retenus ET les points attribués, chaque candidat écarté
expose son motif. Rien n'est caché : l'utilisateur voit pourquoi une pièce est proposée, pourquoi une autre ne l'est pas.

Barème (0–100) :
    compatibilité VALIDÉE avec le modèle demandé ........ 70      (exacte : le modèle figure dans la fiche, vérifié)
    compatibilité DOCUMENTÉE mais non validée ........... 40      (le modèle figure dans la fiche, sans validation : à vérifier)
    catégorie demandée respectée ........................ +10
    qualité de l'exemplaire : grade A +20 · B +10 · C +0  (contrôle qualité réussi, exemplaire précis proposé)
Écartés (avec motif) : catégorie différente, aucun exemplaire certifié disponible, prix au-dessus du budget.
La compatibilité exige l'égalité du modèle après normalisation (casse, espaces) : aucune correspondance « approchante » n'est inventée.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

MAX_PROPOSALS = 5
GRADE_POINTS = {"A": 20, "B": 10, "C": 0}
CATEGORY_LABELS = {"PUMP": "pompe", "ELECTRONIC_BOARD": "carte électronique", "MOTOR": "moteur", "SENSOR": "capteur", "ACCESSORY": "accessoire"}


def normalize(model: str) -> str:
    return re.sub(r"\s+", " ", model.strip()).casefold()


def euros(cents: int) -> str:
    return f"{cents // 100},{cents % 100:02d} €"


@dataclass
class Proposal:
    product_id: int
    product_sku: str
    product_name: str
    unit_id: str
    unit_serial: str
    warehouse_id: int
    grade: str
    price_cents: int
    match_type: str          # EXACT (compatibilité validée) | DOCUMENTED (non validée)
    score: int
    explanation: dict[str, Any] = field(default_factory=dict)


@dataclass
class Excluded:
    product_id: int
    product_sku: str
    product_name: str
    reasons: list[str]


def best_unit(units: list[dict]) -> dict | None:
    """Meilleur exemplaire certifié en stock (JSON de stock-service, snake_case) : grade le plus élevé, puis le plus anciennement certifié, puis numéro de série."""
    certified = [u for u in units if u.get("status") == "IN_STOCK" and u.get("grade") in GRADE_POINTS]
    return min(certified, key=lambda u: (-GRADE_POINTS[u["grade"]], u.get("certified_at") or "", u["serial_number"])) if certified else None


def match(equipment_model: str, category: str | None, budget_cents: int | None, products: list[dict], units_by_product: dict[int, list[dict]]) -> tuple[list[Proposal], list[Excluded], int]:
    """Retourne (propositions classées, candidats écartés, nombre de produits examinés)."""
    wanted = normalize(equipment_model)
    proposals: list[Proposal] = []
    excluded: list[Excluded] = []
    considered = 0
    for p in products:
        if p.get("status") != "ACTIVE" or p.get("lifecycle") != "PUBLISHED":
            continue
        considered += 1
        compat = next((c for c in p.get("compatibility", []) if normalize(c["equipmentModel"]) == wanted), None)
        if compat is None:
            continue  # pas un candidat : pas de bruit dans le rapport
        reasons: list[str] = []
        if category and p["category"] != category:
            reasons.append(f"catégorie demandée : {CATEGORY_LABELS.get(category, category)} ; cette pièce est de catégorie {CATEGORY_LABELS.get(p['category'], p['category'])}")
        unit = best_unit(units_by_product.get(p["productId"], []))
        if unit is None:
            reasons.append("aucun exemplaire contrôlé et disponible (la référence peut exister sans exemplaire certifié)")
        if budget_cents is not None and p["priceCents"] > budget_cents:
            reasons.append(f"prix {euros(p['priceCents'])} supérieur au budget {euros(budget_cents)}")
        if reasons:
            excluded.append(Excluded(p["productId"], p["sku"], p["name"], reasons))
            continue

        validated = bool(compat.get("validated"))
        criteria = []
        if validated:
            src = f" (source : {compat['source']})" if compat.get("source") else ""
            criteria.append({"code": "COMPATIBILITE_VALIDEE", "points": 70, "label": f"Compatibilité validée avec « {equipment_model.strip()} »{src}"})
        else:
            criteria.append({"code": "COMPATIBILITE_DOCUMENTEE", "points": 40, "label": f"Compatibilité documentée avec « {equipment_model.strip()} » mais non validée"})
        if category:
            criteria.append({"code": "CATEGORIE_RESPECTEE", "points": 10, "label": f"Catégorie demandée respectée : {CATEGORY_LABELS.get(category, category)}"})
        grade = unit["grade"]
        serial = unit["serial_number"]
        criteria.append({"code": f"QUALITE_GRADE_{grade}", "points": GRADE_POINTS[grade],
                         "label": f"Exemplaire n° {serial} : contrôle qualité réussi, grade {grade}"})
        score = min(100, sum(c["points"] for c in criteria))
        warnings = [] if validated else ["Compatibilité non validée : à vérifier auprès d'un technicien avant installation."]
        summary = (f"{p['name']} ({p['sku']}) — {'compatibilité validée' if validated else 'compatibilité documentée, non validée'}, "
                   f"exemplaire {serial} de grade {grade}, {euros(p['priceCents'])}.")
        proposals.append(Proposal(p["productId"], p["sku"], p["name"], str(unit["id"]), serial, int(unit["warehouse_id"]), grade, p["priceCents"],
                                  "EXACT" if validated else "DOCUMENTED", score,
                                  {"summary": summary, "criteria": criteria, "warnings": warnings, "score_max": 100}))
    proposals.sort(key=lambda x: (-x.score, x.price_cents, x.product_id))
    return proposals[:MAX_PROPOSALS], excluded, considered

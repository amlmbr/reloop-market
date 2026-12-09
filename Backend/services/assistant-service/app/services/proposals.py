"""Brouillons d'achat (innovation A9) : contenu canonique, empreinte, transitions autorisées. Fonctions PURES ; la persistance est dans repository.py.

Règles (tests unitaires + intégration) :
  - l'approbation est liée à la VERSION et à l'EMPREINTE du contenu : toute modification (lignes, montant) la rend caduque et le brouillon redevient DRAFT ;
  - seul un administrateur approuve, et jamais le créateur du brouillon (séparation des rôles) ;
  - une exécution n'a lieu que sur un brouillon APPROVED dont l'approbation correspond EXACTEMENT au contenu courant, avant expiration ;
  - un rejeu (même clé d'idempotence, retry, changement de fournisseur d'IA) ne crée jamais un deuxième engagement ;
  - les fournisseurs sont SIMULÉS : aucune communication externe, aucun paiement, quel que soit le statut.
"""
from __future__ import annotations

import hashlib
import json
from typing import Any

STATUSES = ("DRAFT", "PENDING_APPROVAL", "APPROVED", "REJECTED", "EXECUTING", "COMPLETED", "FAILED", "EXPIRED")
TERMINAL = frozenset({"REJECTED", "COMPLETED", "FAILED", "EXPIRED"})
# état courant -> états atteignables par une action explicite (l'expiration est traitée à part, à la lecture)
TRANSITIONS = {
    "DRAFT": {"PENDING_APPROVAL", "REJECTED"},
    "PENDING_APPROVAL": {"APPROVED", "REJECTED", "DRAFT"},
    "APPROVED": {"EXECUTING", "REJECTED", "DRAFT"},
    "EXECUTING": {"COMPLETED", "FAILED"},
}
APPROVER_ROLES = frozenset({"admin"})
CREATOR_ROLES = frozenset({"admin", "sales", "logistics"})
EXECUTOR_ROLES = frozenset({"admin"})


def canonical(budget_cents: int, plan_lines: list[dict[str, Any]], supplier: str = "SIMULATED") -> dict[str, Any]:
    """Contenu qui engage : fournisseur, montant total, lignes (référence, quantité, coût unitaire) et dossiers couverts. Tri stable : même contenu, même empreinte."""
    lines = sorted(({"product_id": int(l["product_id"]), "sku": l["sku"], "quantity": int(l["quantity"]), "unit_cost_cents": int(l["unit_cost_cents"]),
                     "demands": sorted(c["demand_id"] for c in l.get("covers", []))} for l in plan_lines), key=lambda l: l["product_id"])
    total = sum(l["quantity"] * l["unit_cost_cents"] for l in lines)
    return {"supplier": supplier, "currency": "EUR", "budget_cents": int(budget_cents), "total_cents": total, "lines": lines}


def canonical_multi(budget_cents: int, plan: dict[str, Any], supplier: str = "SIMULATED") -> dict[str, Any]:
    """Contenu d'un brouillon construit sur le plan d'achats MULTI-PIÈCES (A5 `parts=multi`). Mêmes lignes d'achat que `canonical` (référence, quantité, coût unitaire, dossiers), plus :
      - `covers` de chaque ligne : (dossier, catégorie de la pièce) — on sait quel besoin chaque achat satisfait (pièce principale ou complémentaire) ;
      - `coverage` : pour chaque dossier retenu qui exige un achat, TOUTES ses pièces avec leur couverture (`STOCK` ou `PURCHASE`) ;
      - `already_covered` : dossiers entièrement couverts par le stock (aucune ligne d'achat) ;
    Une pièce déjà couverte par le stock reste donc identifiable sans jamais devenir une ligne d'achat. Tout est dans l'empreinte : le moindre changement invalide l'approbation."""
    base = canonical(budget_cents, plan["lines"], supplier)
    by_pid = {l["product_id"]: l for l in plan["lines"]}
    for l in base["lines"]:
        l["covers"] = sorted(({"demand_id": c["demand_id"], "part_category": c.get("part_category")} for c in by_pid[l["product_id"]].get("covers", [])), key=lambda c: (c["demand_id"], str(c["part_category"])))
    coverage, covered = [], []
    for d in sorted(plan.get("dossiers", []), key=lambda d: d["demand_id"]):
        if d["status"] != "FUNDED":
            continue
        parts = [{"category": p["category"], "product_id": p["product_id"], "sku": p["sku"], "coverage": p["coverage"], "quantity_to_buy": p["to_buy"], "unit_cost_cents": p["unit_cost_cents"]} for p in d["parts"]]
        entry = {"demand_id": d["demand_id"], "equipment_model": d["equipment_model"], "status": "COVERED", "parts": parts}
        (coverage if any(p["coverage"] == "PURCHASE" for p in parts) else covered).append(entry)
    base.update({"parts_mode": "multi", "coverage": coverage, "already_covered": [{k: v for k, v in c.items() if k != "status"} for c in covered]})
    return base


def incomplete_dossiers(content: dict[str, Any]) -> list[str]:
    """Dossiers d'un brouillon multi dont une pièce À ACHETER n'a plus de ligne (ligne retirée) : un brouillon qui ne couvre pas toutes les pièces d'un dossier ciblé ne se soumet pas."""
    if content.get("parts_mode") != "multi":
        return []
    have = {l["product_id"] for l in content["lines"]}
    return sorted(c["demand_id"] for c in content.get("coverage", []) if c.get("status") == "INCOMPLETE" or any(p["coverage"] == "PURCHASE" and p["product_id"] not in have for p in c["parts"]))


def content_hash(content: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(content, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")).hexdigest()


def can_transition(frm: str, to: str) -> bool:
    return to in TRANSITIONS.get(frm, set())


def remove_lines(content: dict[str, Any], product_ids: set[int]) -> dict[str, Any]:
    """Retire des lignes (modification volontaire d'un brouillon) et recalcule le total : le contenu, donc l'empreinte, change.
    Brouillon multi : les dossiers dont une pièce à acheter vient d'être retirée passent à `INCOMPLETE` (avec les pièces manquantes) ; le brouillon ne pourra plus être soumis tel quel."""
    lines = [l for l in content["lines"] if l["product_id"] not in product_ids]
    out = {**content, "lines": lines, "total_cents": sum(l["quantity"] * l["unit_cost_cents"] for l in lines)}
    if content.get("parts_mode") == "multi" and len(lines) != len(content["lines"]):
        cov = []
        for c in content.get("coverage", []):
            missing = [p["category"] for p in c["parts"] if p["coverage"] == "PURCHASE" and p["product_id"] in product_ids]
            cov.append({**c, "status": "INCOMPLETE", "missing": sorted(set(c.get("missing", [])) | set(missing))} if missing or c.get("status") == "INCOMPLETE" else c)
        out["coverage"] = cov
    return out

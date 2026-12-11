"""Règle « saturation d'entrepôt » (ADR-036) : fonctions PURES, sans Spark ni base, donc testables seules et comparables à la vue `warehouse_occupancy` du stock-service.

Un entrepôt est saturé quand ses unités présentes dépassent STRICTEMENT 90 % de sa capacité : `used * 100 > capacity * 90`, en nombres ENTIERS (aucun arrondi, aucun flottant :
exactement 90 % n'est pas une saturation, 90,1 % l'est). Sévérité : AVERTISSEMENT au-dessus de 90 %, CRITIQUE quand l'entrepôt est plein (utilisé ≥ capacité).
L'état de l'entrepôt (capacité, unités présentes APRÈS le mouvement) est porté par l'événement `stock.movement` lui-même : aucune lecture de la base d'un autre service.
"""
from __future__ import annotations

THRESHOLD_PERCENT = 90
ALERT_TYPE = "WAREHOUSE_SATURATION"


def is_saturated(used: int, capacity: int) -> bool:
    if capacity <= 0 or used < 0:
        raise ValueError("capacité strictement positive et unités présentes positives ou nulles attendues")
    return used * 100 > capacity * THRESHOLD_PERCENT


def severity(used: int, capacity: int) -> str:
    return "CRITICAL" if used >= capacity else "WARNING"


def fill_percent(used: int, capacity: int) -> str:
    """Taux de remplissage d'affichage (une décimale, arrondi au plus proche) : JAMAIS utilisé pour décider."""
    tenths = (used * 1000 + capacity // 2) // capacity
    return f"{tenths // 10},{tenths % 10}"


def alert_key(warehouse_id: int) -> str:
    return f"{ALERT_TYPE}:{warehouse_id}"


def message(warehouse_id: int, used: int, capacity: int) -> str:
    return (f"Entrepôt {warehouse_id} : {used} unité(s) pour une capacité de {capacity} ({fill_percent(used, capacity)} % ; alerte au-dessus de {THRESHOLD_PERCENT} %).")

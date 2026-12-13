"""Règles PURES du centre d'alertes (ADR-033) : qui voit et traite quel type, transitions de traitement autorisées, repères de l'incident. Aucun accès base ni réseau : testé seul."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

ALERT_TYPES = ("LOW_STOCK", "WAREHOUSE_SATURATION", "PAYMENT_FAILURE", "ORDER_SPIKE", "CART_ABANDONED")
HANDLING = ("UNACKNOWLEDGED", "ACKNOWLEDGED", "ASSIGNED", "DEFERRED")
TEAMS = ("logistics", "admin", "catalog_manager", "analyst", "sales")
MAX_DEFERRAL = timedelta(days=7)

# Qui TRAITE (acquitter, affecter, commenter, différer) quel type d'alerte. Qui LIT : ces rôles plus l'analyse (lecture seule). La dérogation (fermeture manuelle d'une condition encore
# active) est réservée à l'administration. catalog_manager : aucune alerte de qualité du catalogue n'existe encore, il ne voit donc aucun type.
HANDLERS: dict[str, frozenset[str]] = {
    "LOW_STOCK": frozenset({"admin", "logistics"}),
    "WAREHOUSE_SATURATION": frozenset({"admin", "logistics"}),
    "PAYMENT_FAILURE": frozenset({"admin"}),
    "ORDER_SPIKE": frozenset({"admin"}),
    "CART_ABANDONED": frozenset({"admin"}),     # comme « pic de commandes » : l'équipe ventes est RESPONSABLE de la règle (alert_rule_ownership), l'administration traite (ADR-039)
}
READ_ONLY_ROLES = frozenset({"analyst"})
OVERRIDE_ROLES = frozenset({"admin"})


def readable_types(roles: frozenset[str] | set[str]) -> list[str]:
    """Types que ces rôles peuvent consulter (l'analyse lit tout, en lecture seule)."""
    if roles & READ_ONLY_ROLES:
        return list(ALERT_TYPES)
    return [t for t in ALERT_TYPES if roles & HANDLERS[t]]


def can_handle(roles: frozenset[str] | set[str], alert_type: str) -> bool:
    return bool(roles & HANDLERS.get(alert_type, frozenset()))


def can_override(roles: frozenset[str] | set[str]) -> bool:
    return bool(roles & OVERRIDE_ROLES)


def condition(resolved_at: datetime | None) -> str:
    """Condition métier de l'incident : ACTIVE tant que le moteur ne l'a pas résolue, quoi qu'ait fait l'équipe."""
    return "RESOLVED" if resolved_at else "ACTIVE"


def effective_handling(handling_state: str, deferred_until: datetime | None, now: datetime | None = None) -> str:
    """Un incident différé dont la date est passée redevient « non acquitté » (le worker l'écrit aussi ; la lecture ne ment pas dans l'intervalle)."""
    now = now or datetime.now(timezone.utc)
    if handling_state == "DEFERRED" and deferred_until and deferred_until <= now:
        return "UNACKNOWLEDGED"
    return handling_state


def validate_deferral(until: datetime, now: datetime | None = None) -> str | None:
    """None si la date de report est acceptable (future, 7 jours au plus), sinon la raison du refus."""
    now = now or datetime.now(timezone.utc)
    if until.tzinfo is None:
        return "la date de report doit porter un fuseau horaire"
    if until <= now:
        return "la date de report doit être dans le futur"
    if until - now > MAX_DEFERRAL:
        return "report de 7 jours au plus"
    return None


def related(alert_type: str, subject: str | None) -> dict | None:
    """Objet concerné, pour le lien de l'écran : « produit/entrepôt » -> stock ; aucun lien inventé quand le sujet est inconnu."""
    if alert_type in ("LOW_STOCK", "WAREHOUSE_SATURATION") and subject:
        parts = subject.split("/")
        if alert_type == "LOW_STOCK" and len(parts) == 2 and all(p.isdigit() for p in parts):
            return {"kind": "stock", "product_id": int(parts[0]), "warehouse_id": int(parts[1])}
        if alert_type == "WAREHOUSE_SATURATION" and parts[0].isdigit():
            return {"kind": "warehouse", "warehouse_id": int(parts[0])}
    if alert_type in ("PAYMENT_FAILURE", "ORDER_SPIKE"):
        return {"kind": "orders"}
    return None

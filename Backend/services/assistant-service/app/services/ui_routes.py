"""Registre des actions d'INTERFACE : liste fermée de routes, de types d'action et de paramètres typés. Aucune URL arbitraire, aucun JavaScript, aucune commande.

Le modèle ne fait que PROPOSER une intention (route_id + paramètres). Ce module la VALIDE (route connue, type permis pour cette route, paramètres typés, rôle de l'utilisateur) ;
l'existence et l'accès à l'objet visé sont vérifiés ailleurs par l'API métier avec le jeton de l'utilisateur. Le client traduit ensuite un route_id en route Expo Router
connue DE SON CÔTÉ : le serveur n'envoie jamais de chemin. L'identité de l'acteur vient de la session, jamais d'un argument du modèle.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

ORDER_STATUSES = ["PENDING", "STOCK_RESERVED", "PAYMENT_PENDING", "PAID", "PREPARING", "SHIPPED", "DELIVERED", "PAYMENT_FAILED", "CANCELLED", "COMPENSATION_PENDING", "CANCELLING"]
# Statuts que la page Commandes du back-office SAIT filtrer : une action ne propose que des filtres réellement appliqués par l'interface (pas de filtre silencieusement ignoré).
UI_ORDER_STATUSES = ["PENDING", "PAYMENT_PENDING", "PAID", "PREPARING", "SHIPPED", "DELIVERED", "PAYMENT_FAILED", "CANCELLED"]
REPAIR_STATUSES = ["SUBMITTED", "MATCHED", "NO_MATCH", "ACCEPTED", "COMPLETED", "CANCELLED"]
CATEGORIES = ["PUMP", "ELECTRONIC_BOARD", "MOTOR", "SENSOR", "ACCESSORY"]
PERIODS = ["today", "yesterday", "7d", "30d"]
SECTIONS = ["kpis", "alerts", "matches", "pipeline", "stock"]
ACTION_TYPES = ["navigate", "apply_filters", "open_detail", "prefill_draft", "highlight_section"]
# Secteurs connus d'origine (référentiel du catalogue) ; ceux qu'un administrateur ajoute sont appris à la lecture du référentiel (know_sectors). Un code inconnu reste refusé.
SECTORS = ["AUTOMOTIVE", "AERONAUTICS", "INDUSTRIAL", "HOME_APPLIANCES", "AGRICULTURE", "CONSTRUCTION", "OTHER"]


def know_sectors(codes: list[str]) -> None:
    for code in codes:
        if re.fullmatch(r"[A-Z][A-Z0-9_]{1,39}", code) and code not in SECTORS:
            SECTORS.append(code)
CUSTOMER = frozenset({"customer"})
INT_RE = re.compile(r"^[0-9]{1,12}$")

UUID_RE = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
STAFF = frozenset({"admin", "catalog_manager", "analyst", "logistics", "sales"})


@dataclass(frozen=True)
class Route:
    route_id: str
    roles: frozenset[str]
    types: tuple[str, ...]
    params: dict[str, dict[str, Any]] = field(default_factory=dict)      # nom -> {type: enum|uuid|str|number, values?, max?}
    object_param: str | None = None                                       # paramètre désignant un objet à vérifier par l'API (accès au dossier, au brouillon)
    object_kind: str | None = None                                        # repair | order | product | proposal : comment l'existence ET l'accès sont vérifiés (jeton de l'utilisateur)
    required: tuple[str, ...] = ()


ROUTES: dict[str, Route] = {r.route_id: r for r in [
    Route("overview", STAFF, ("navigate", "highlight_section"), {"section": {"type": "enum", "values": SECTIONS}}),
    Route("orders_list", frozenset({"admin", "analyst", "logistics", "sales"}), ("navigate", "apply_filters"),
          {"status": {"type": "enum", "values": UI_ORDER_STATUSES}, "period": {"type": "enum", "values": PERIODS}}),
    Route("catalog", STAFF, ("navigate", "apply_filters"), {"q": {"type": "str", "max": 60}, "category": {"type": "enum", "values": CATEGORIES}}),
    Route("logistics", frozenset({"admin", "analyst", "logistics", "catalog_manager"}), ("navigate",)),
    Route("observability", frozenset({"admin"}), ("navigate",)),
    Route("alerts", frozenset({"admin", "analyst", "logistics"}), ("navigate",)),                    # comme `alerts.read` du back-office (le traitement dépend du type d'alerte et est vérifié par l'API)
    Route("deliveries", frozenset({"admin", "analyst", "logistics"}), ("navigate",)),               # comme `deliveries.read` du back-office
    Route("reports", STAFF, ("navigate",)),
    Route("receipts", frozenset({"admin", "logistics", "analyst"}), ("navigate", "open_detail"), {"batch_id": {"type": "uuid"}}),
    Route("repairs_list", frozenset({"admin", "sales", "logistics", "analyst"}), ("navigate", "apply_filters"), {"status": {"type": "enum", "values": REPAIR_STATUSES}}),
    Route("repair_detail", frozenset({"admin", "sales", "logistics", "analyst"}), ("open_detail",), {"repair_id": {"type": "uuid"}}, object_param="repair_id", required=("repair_id",)),
    Route("procurement", frozenset({"admin", "sales", "logistics", "analyst"}), ("navigate", "prefill_draft"), {"budget_eur": {"type": "number", "min": 0, "max": 200000}}),
    Route("procurement_draft", frozenset({"admin", "sales", "logistics", "analyst"}), ("open_detail",), {"proposal_id": {"type": "uuid"}}, object_param="proposal_id", required=("proposal_id",)),
    # ---- front-office : routes du CLIENT uniquement (aucun rôle interne n'y accède, aucune route interne n'est visible d'un client) ----
    Route("shop_home", CUSTOMER, ("navigate",)),
    Route("shop_catalog", CUSTOMER, ("navigate", "apply_filters"), {"q": {"type": "str", "max": 60}, "category": {"type": "enum", "values": CATEGORIES}, "sector": {"type": "enum", "values": SECTORS}}),
    Route("shop_product", CUSTOMER, ("open_detail",), {"product_id": {"type": "int"}, "qty": {"type": "number", "min": 1, "max": 99}}, object_param="product_id", object_kind="product", required=("product_id",)),
    Route("shop_cart", CUSTOMER, ("navigate",)),
    Route("shop_orders", CUSTOMER, ("navigate",)),
    Route("shop_order_detail", CUSTOMER, ("open_detail",), {"order_id": {"type": "int"}}, object_param="order_id", object_kind="order", required=("order_id",)),
    Route("shop_repairs", CUSTOMER, ("navigate",)),
    Route("shop_repair_detail", CUSTOMER, ("open_detail",), {"repair_id": {"type": "uuid"}}, object_param="repair_id", object_kind="repair", required=("repair_id",)),
    Route("shop_repair_new", CUSTOMER, ("prefill_draft",), {"equipment_model": {"type": "str", "max": 80}, "category": {"type": "enum", "values": CATEGORIES}, "symptom": {"type": "str", "max": 300}, "budget_eur": {"type": "number", "min": 0, "max": 200000}}),
    Route("shop_help", CUSTOMER, ("navigate",)),
]}
# Les routes de réparation déjà existantes portent leur nature d'objet pour la vérification d'accès.
for _rid, _kind in (("repair_detail", "repair"), ("procurement_draft", "proposal")):
    ROUTES[_rid] = Route(**{**ROUTES[_rid].__dict__, "object_kind": _kind})


class UiActionError(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code, self.message = code, message


def public_catalog(roles: frozenset[str] | set[str]) -> list[dict[str, Any]]:
    """Routes que CET utilisateur peut viser (montré au modèle : on n'expose que ce qui est autorisé)."""
    return [{"route_id": r.route_id, "types": list(r.types), "params": {k: v.get("values") or v["type"] for k, v in r.params.items()}} for r in ROUTES.values() if r.roles & set(roles)]


def validate(action_type: str, route_id: str, params: dict[str, Any] | None, roles: frozenset[str] | set[str]) -> dict[str, Any]:
    """Valide une intention ; renvoie les paramètres NORMALISÉS (typés) ou lève UiActionError. Rien n'est exécuté ici."""
    params = params or {}
    if action_type not in ACTION_TYPES:
        raise UiActionError("UNKNOWN_ACTION_TYPE", f"type d'action inconnu : {action_type}")
    route = ROUTES.get(route_id)
    if route is None:
        raise UiActionError("UNKNOWN_ROUTE", f"route inconnue : {route_id}")
    if not (route.roles & set(roles)):
        raise UiActionError("ROUTE_FORBIDDEN", "cette page n'est pas accessible avec vos droits")
    if action_type not in route.types:
        raise UiActionError("TYPE_NOT_ALLOWED_FOR_ROUTE", f"« {action_type} » n'est pas permis pour {route_id}")
    unknown = set(params) - set(route.params)
    if unknown:
        raise UiActionError("UNKNOWN_PARAM", f"paramètre non autorisé : {sorted(unknown)[0]}")
    clean: dict[str, Any] = {}
    for name, spec in route.params.items():
        if name not in params or params[name] in (None, ""):
            continue
        v = params[name]
        t = spec["type"]
        if t == "enum":
            if v not in spec["values"]:
                raise UiActionError("INVALID_PARAM", f"{name} doit valoir {', '.join(spec['values'])}")
        elif t == "int":
            if isinstance(v, bool) or not (isinstance(v, int) or (isinstance(v, str) and INT_RE.match(v))) or not INT_RE.match(str(v)):
                raise UiActionError("INVALID_PARAM", f"{name} doit être un nombre entier")
            v = int(v)
        elif t == "uuid":
            if not isinstance(v, str) or not UUID_RE.match(v):
                raise UiActionError("INVALID_PARAM", f"{name} doit être un identifiant")
            v = v.lower()
        elif t == "str":
            if not isinstance(v, str) or len(v) > spec.get("max", 60):
                raise UiActionError("INVALID_PARAM", f"{name} trop long")
        elif t == "number":
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not (spec.get("min", 0) <= v <= spec.get("max", 1e9)):
                raise UiActionError("INVALID_PARAM", f"{name} hors limites")
        clean[name] = v
    for name in route.required:
        if name not in clean:
            raise UiActionError("MISSING_PARAM", f"paramètre requis : {name}")
    if action_type == "apply_filters" and not clean:
        raise UiActionError("MISSING_PARAM", "aucun filtre fourni")
    if action_type == "highlight_section" and "section" not in clean:
        raise UiActionError("MISSING_PARAM", "section requise")
    if action_type == "prefill_draft" and route_id == "procurement" and "budget_eur" not in clean:
        raise UiActionError("MISSING_PARAM", "budget_eur requis")
    if action_type == "prefill_draft" and route_id == "shop_repair_new" and not clean:
        raise UiActionError("MISSING_PARAM", "aucune information à préremplir")
    return clean

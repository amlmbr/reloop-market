"""Outils de l'assistant CLIENT (front-office). Registre SÉPARÉ de celui du personnel : un client ne reçoit AUCUN outil interne (stock détaillé, plan d'achats, documents internes, coûts, indicateurs).

Règles de ce module :
  * l'identité vient du jeton (le jeton du client est rejoué vers la passerelle : ce sont les API métier qui bornent ses commandes et ses dossiers à SES objets) ;
    aucun outil n'accepte un `customer_id` : il n'y a donc aucun paramètre à falsifier ;
  * les prix, états et disponibilités viennent des API, avec leur date de lecture ; une compatibilité n'est dite « validée » que si le catalogue la porte comme telle ;
  * les explications de statut sont des TABLES DÉTERMINISTES (pas de texte inventé par le modèle) ;
  * les « préparations » (demande de réparation, panier) n'écrivent rien chez les services métier : elles enregistrent une action d'INTERFACE validée que le client confirme lui-même.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from ..exceptions import ToolError
from . import ui_routes
from .tools import ToolContext, ToolOutput, ToolSpec, _euros, _key, _short, _src, propose_ui_action

CUSTOMER = frozenset({"customer"})

ORDER_STATUS_EXPLAIN = {
    "PENDING": "Commande enregistrée ; la réservation du stock est en cours.",
    "STOCK_RESERVED": "Les pièces sont réservées pour vous ; le paiement va être demandé.",
    "PAYMENT_PENDING": "En attente du résultat du paiement ; rien n'est expédié avant sa confirmation.",
    "PAID": "Paiement confirmé ; la commande attend sa préparation.",
    "PREPARING": "Commande en préparation dans l'entrepôt.",
    "SHIPPED": "Commande expédiée.",
    "DELIVERED": "Commande livrée.",
    "PAYMENT_FAILED": "Le paiement a été refusé ; les pièces réservées sont rendues au stock. Vous pouvez repasser commande.",
    "CANCELLED": "Commande annulée ; aucune pièce n'est plus réservée pour vous.",
    "COMPENSATION_PENDING": "Une annulation est en cours (remise en stock) ; le statut final sera mis à jour.",
    "CANCELLING": "Annulation demandée : votre paiement est remboursé (simulation) et les pièces sont remises en stock.",
}
PAID_STATUSES = ("PAID", "PREPARING", "SHIPPED", "DELIVERED")
REPAIR_STATUS_EXPLAIN = {
    "SUBMITTED": "Demande enregistrée ; la recherche de pièces compatibles n'a pas encore abouti.",
    "MATCHED": "Des pièces compatibles vous sont proposées ; rien n'est réservé tant que vous n'avez pas accepté une proposition.",
    "NO_MATCH": "Aucune pièce compatible et disponible n'a été trouvée pour l'instant ; la demande reste suivie.",
    "ACCEPTED": "Vous avez accepté une proposition ; la pièce est réservée pour ce dossier.",
    "COMPLETED": "Dossier terminé.",
    "CANCELLED": "Dossier annulé.",
}
ORDER_STATUSES = list(ORDER_STATUS_EXPLAIN)
REPAIR_STATUSES = list(REPAIR_STATUS_EXPLAIN)

PRODUCT_QUERY = """query($id: Int!){ product(productId: $id){ productId sku name category description priceCents currency status lifecycle condition sector brand manufacturerRef
  compatibility{ equipmentModel validated source verifiedAt } } }"""
SEARCH_QUERY = """query($f: ProductFilter, $n: Int!){ products(filter: $f, sort: NAME_ASC, page: 1, pageSize: $n){ total items{ productId sku name category priceCents currency condition sector brand
  manufacturerRef compatibility{ equipmentModel validated source verifiedAt } } } }"""


# ---- fonctions pures (testées sans réseau) --------------------------------------------------------------------------------------------
def availability_view(av: dict | None, fetched_at: str) -> dict[str, Any]:
    """Disponibilité telle que l'API Stock la renvoie, ou « inconnue » : l'absence de donnée n'est jamais un zéro."""
    if av is None:
        return {"status": "UNKNOWN", "quantity_available": None, "note": "disponibilité non lue (service Stock injoignable)", "fetched_at": fetched_at}
    label = {"IN_STOCK": "en stock", "LOW": "stock faible", "OUT_OF_STOCK": "indisponible"}.get(av.get("status"), "inconnue")
    return {"status": av.get("status"), "label": label, "quantity_available": av.get("quantity_available"), "fetched_at": fetched_at}


def compatibility_statement(product: dict, equipment_model: str) -> dict[str, Any]:
    """Compatibilité d'un produit avec un modèle d'équipement, SANS rien déduire : validée, documentée non validée, ou aucune information."""
    wanted = equipment_model.strip().casefold()
    entries = product.get("compatibility") or []
    exact = [c for c in entries if c["equipmentModel"].strip().casefold() == wanted]
    near = [c for c in entries if wanted and wanted in c["equipmentModel"].strip().casefold() and c not in exact]
    if exact and exact[0].get("validated"):
        c = exact[0]
        return {"status": "VALIDATED", "statement": f"Compatibilité validée avec « {c['equipmentModel']} »" + (f" (source : {c['source']})" if c.get("source") else " (source non renseignée)") + (f", vérifiée le {c['verifiedAt'][:10]}" if c.get("verifiedAt") else "") + ".",
                "missing": []}
    if exact:
        return {"status": "DOCUMENTED_NOT_VALIDATED", "statement": f"Compatibilité documentée avec « {exact[0]['equipmentModel']} » mais NON validée : elle ne vaut pas garantie.",
                "missing": ["validation de la compatibilité par ReLoop"]}
    if near:
        return {"status": "SIMILAR_MODEL_ONLY", "statement": "Aucune compatibilité documentée pour ce modèle exact ; des modèles proches existent dans le catalogue : " + ", ".join(c["equipmentModel"] for c in near[:3]) + ". Ce n'est pas une compatibilité.",
                "missing": ["compatibilité documentée pour le modèle exact"]}
    return {"status": "NO_INFORMATION", "statement": "Aucune compatibilité n'est documentée pour ce modèle : l'information est manquante, ReLoop ne peut pas l'affirmer.", "missing": ["compatibilité documentée", "validation"]}


def compare_offers_view(offers: list[dict]) -> dict[str, Any]:
    """Tableau comparatif DÉTERMINISTE (prix, état documenté, disponibilité). Aucun « meilleur choix » n'est inventé : seuls des faits calculés sont fournis."""
    rows = []
    for o in offers:
        rows.append({"product_id": o["product_id"], "sku": o["sku"], "name": o["name"], "price_eur": o["price_eur"], "condition": o.get("condition") or "non renseigné",
                     "availability": o["availability"]["status"], "quantity_available": o["availability"].get("quantity_available")})
    buyable = [r for r in rows if r["availability"] in ("IN_STOCK", "LOW") and r["price_eur"] is not None]
    cheapest = min(buyable, key=lambda r: r["price_eur"]) if buyable else None
    notes = []
    if cheapest:
        notes.append(f"Prix le plus bas parmi les offres disponibles : {cheapest['name']} ({cheapest['price_eur']:.2f} €).")
    else:
        notes.append("Aucune de ces offres n'est annoncée disponible.")
    if any(r["condition"] == "non renseigné" for r in rows):
        notes.append("L'état n'est pas renseigné pour certaines offres : il ne peut pas être comparé.")
    unknown = [r["sku"] for r in rows if r["availability"] == "UNKNOWN"]
    if unknown:
        notes.append("Disponibilité non lue pour : " + ", ".join(unknown) + ".")
    return {"rows": rows, "cheapest_available_product_id": cheapest["product_id"] if cheapest else None, "notes": notes}


def _product_view(p: dict, av: dict | None, fetched_at: str) -> dict[str, Any]:
    comp = p.get("compatibility") or []
    return {"product_id": p["productId"], "sku": p["sku"], "name": p["name"], "category": p["category"], "price_eur": _euros(p.get("priceCents")), "currency": p.get("currency"),
            "condition": p.get("condition"), "sector": p.get("sector"), "brand": p.get("brand"), "manufacturer_ref": p.get("manufacturerRef"),
            "validated_models": [c["equipmentModel"] for c in comp if c.get("validated")][:8], "documented_not_validated_models": [c["equipmentModel"] for c in comp if not c.get("validated")][:8],
            "availability": availability_view(av, fetched_at)}


async def _availability(ctx: ToolContext, ids: list[int]) -> tuple[dict[int, dict], str]:
    now = ctx.now().isoformat()
    try:
        rows = await ctx.gateway.request("GET", "/v1/availability", ctx.token, params={"product_ids": ",".join(str(i) for i in ids)})
    except Exception:  # noqa: BLE001  (service Stock injoignable : « inconnue », jamais zéro)
        return {}, now
    return {r["product_id"]: r for r in rows}, now


async def _graphql(ctx: ToolContext, query: str, variables: dict) -> dict:
    body = await ctx.gateway.request("POST", "/v1/catalog/graphql", ctx.token, json_body={"query": query, "variables": variables})
    if body.get("errors"):
        raise ToolError("le catalogue a refusé la requête")
    return body["data"]


# ---- outils ----------------------------------------------------------------------------------------------------------------------------
async def customer_search_parts(ctx: ToolContext, a: dict) -> ToolOutput:
    f: dict[str, Any] = {"lifecycle": "PUBLISHED", "status": "ACTIVE"}
    if a.get("query"):
        f["search"] = a["query"]
    if a.get("category"):
        f["category"] = a["category"]
    if a.get("sector"):
        f["sector"] = a["sector"]
    d = (await _graphql(ctx, SEARCH_QUERY, {"f": f, "n": 20}))["products"]
    items = d["items"]
    eq = (a.get("equipment_model") or "").strip().casefold()
    if eq:
        items = [p for p in items if any(eq in c["equipmentModel"].casefold() for c in p.get("compatibility") or [])]
    items = items[:8]
    av, at = await _availability(ctx, [p["productId"] for p in items]) if items else ({}, ctx.now().isoformat())
    views = [_product_view(p, av.get(p["productId"]), at) for p in items]
    out = {"total_in_catalog_for_text_filters": d["total"], "shown": len(views), "items": views,
           "note": "prix et disponibilité lus dans les API à la date indiquée ; ils peuvent changer avant la commande"}
    return ToolOutput(out, _src("POST /v1/catalog/graphql products + GET /v1/availability", {k: v for k, v in a.items() if v}, ctx.now()), f"{len(views)} référence(s) trouvée(s)")


async def _public_product_full(ctx: ToolContext, product_id: int) -> dict:
    p = (await _graphql(ctx, PRODUCT_QUERY, {"id": int(product_id)})).get("product")
    if not p or p.get("lifecycle") != "PUBLISHED" or p.get("status") != "ACTIVE":
        raise ToolError("référence introuvable ou non proposée à la vente")
    return p


async def customer_get_part(ctx: ToolContext, a: dict) -> ToolOutput:
    p = await _public_product_full(ctx, a["product_id"])
    av, at = await _availability(ctx, [p["productId"]])
    v = _product_view(p, av.get(p["productId"]), at)
    return ToolOutput(v, _src("POST /v1/catalog/graphql product + GET /v1/availability", {"product_id": p["productId"]}, ctx.now()), f"référence {p['sku']}")


async def customer_explain_compatibility(ctx: ToolContext, a: dict) -> ToolOutput:
    p = await _public_product_full(ctx, a["product_id"])
    out = {"product_id": p["productId"], "sku": p["sku"], "equipment_model": a["equipment_model"], **compatibility_statement(p, a["equipment_model"])}
    return ToolOutput(out, _src("POST /v1/catalog/graphql product", {"product_id": p["productId"]}, ctx.now()), out["statement"])


async def customer_compare_offers(ctx: ToolContext, a: dict) -> ToolOutput:
    ids = list(dict.fromkeys(a["product_ids"]))[:5]
    if len(ids) < 2:
        raise ToolError("au moins deux références différentes sont nécessaires pour comparer")
    av, at = await _availability(ctx, ids)
    offers = []
    for i in ids:
        p = await _public_product_full(ctx, i)
        offers.append(_product_view(p, av.get(i), at))
    out = compare_offers_view(offers)
    out["fetched_at"] = at
    return ToolOutput(out, _src("POST /v1/catalog/graphql product + GET /v1/availability", {"product_ids": ids}, ctx.now()), f"comparaison de {len(offers)} offres")


def _order_row(o: dict) -> dict:
    st = o["status"]
    return {"id": o["id"], "status": st, "explanation": ORDER_STATUS_EXPLAIN.get(st, "Statut non documenté : consultez la page de la commande."), "total_eur": _euros(o.get("total_cents")),
            "currency": o.get("currency"), "created_at": o["created_at"], "updated_at": o.get("updated_at"), "ticket_number": o.get("ticket_number")}


async def list_my_orders(ctx: ToolContext, a: dict) -> ToolOutput:
    params: dict[str, Any] = {"page_size": min(a.get("limit", 10), 20), "sort": "created_desc"}
    if a.get("status"):
        params["status"] = a["status"]
    data = await ctx.gateway.request("GET", "/v1/orders", ctx.token, params=params)            # l'API ne renvoie QUE les commandes du client du jeton
    items = [_order_row(o) for o in data.get("items", [])]
    return ToolOutput({"total": data.get("total"), "items": items}, _src("GET /v1/orders", {k: v for k, v in params.items() if k != "sort"}, ctx.now()), f"{data.get('total')} commande(s)")


async def get_my_order(ctx: ToolContext, a: dict) -> ToolOutput:
    o = await ctx.gateway.request("GET", f"/v1/orders/{int(a['order_id'])}", ctx.token)        # 404 si la commande n'est pas la sienne
    row = _order_row(o)
    row["lines"] = [{"product_id": l.get("product_id"), "name": l.get("name"), "quantity": l.get("quantity"), "unit_price_eur": _euros(l.get("unit_price_cents")),
                     "discount_percent": l.get("discount_percent")} for l in (o.get("items") or [])][:20]
    sh = o.get("shipment")
    if sh:
        row["shipment"] = {"ticket_number": sh["ticket_number"], "carrier": sh.get("carrier"), "status": sh["status"], "can_cancel": bool(sh.get("can_cancel")),
                           "cancel_reason_code": sh.get("cancel_reason_code"), "events": [{"code": e["code"], "at": e["at"], "detail": e.get("detail")} for e in sh.get("events", [])]}
    row["history"] = [{"to_status": h.get("to_status"), "changed_at": h.get("changed_at")} for h in (o.get("history") or [])][-10:]
    return ToolOutput(row, _src("GET /v1/orders/{id}", {"order_id": o["id"]}, ctx.now()), f"commande {o['id']} : {o['status']}")


async def recommend_for_me(ctx: ToolContext, a: dict) -> ToolOutput:
    """Suggestions « souvent acheté avec » à partir de MES dernières commandes payées (modèle de repairs-service ; remise calculée par orders-service)."""
    data = await ctx.gateway.request("GET", "/v1/orders", ctx.token, params={"page_size": 10, "sort": "created_desc"})       # l'API ne renvoie que mes commandes
    paid = [o for o in data.get("items", []) if o["status"] in PAID_STATUSES][:3]
    if not paid:
        return ToolOutput({"basis_orders": [], "items": [], "note": "aucune commande payée : rien à partir de quoi recommander"},
                          _src("GET /v1/orders", {"page_size": 10}, ctx.now()), "aucune commande payée")
    names: dict[int, str] = {}
    for o in paid:
        detail = await ctx.gateway.request("GET", f"/v1/orders/{o['id']}", ctx.token)
        for line in detail.get("items") or []:
            names.setdefault(line["product_id"], line.get("name") or f"référence {line['product_id']}")
    rec = await ctx.gateway.request("GET", "/v1/recommendations/basket", ctx.token, params={"product_ids": list(names)[:20], "limit": 4})
    items = [{"product_id": i["product_id"], "sku": i["sku"], "name": i["name"], "price_eur": _euros(i.get("price_cents")), "discount_percent": i.get("discount_percent"),
              "discounted_price_eur": _euros(i.get("discounted_price_cents")) if i.get("discounted_price_cents") is not None else None,
              "with_product": names.get(i.get("with_product_id")), "estimated": bool(i.get("estimated")), "shared_equipment_models": i.get("shared_equipment_models") or []}
             for i in rec.get("items", [])]
    out = {"basis_orders": [o["id"] for o in paid], "items": items, "model_version": rec.get("model_version"), "training_data": rec.get("training_data"),
           "note": "suggestions d'un modèle appris sur des paniers simulés ; stock et compatibilité vérifiés ; le prix facturé est calculé par le serveur"}
    return ToolOutput(out, _src("GET /v1/orders + GET /v1/recommendations/basket", {"orders": out["basis_orders"]}, ctx.now()), f"{len(items)} suggestion(s)")


def _repair_row(r: dict, now: datetime) -> dict:
    created = datetime.fromisoformat(r["created_at"].replace("Z", "+00:00"))
    return {"id": r["id"], "ref": _short(r["id"]), "status": r["status"], "explanation": REPAIR_STATUS_EXPLAIN.get(r["status"], "Statut non documenté."), "equipment_model": r["equipment_model"],
            "category": r.get("category"), "age_days": (now - created).days, "symptom": (r.get("symptom") or "")[:160]}


async def list_my_repairs(ctx: ToolContext, a: dict) -> ToolOutput:
    params: dict[str, Any] = {"page_size": 50}
    if a.get("status"):
        params["status"] = a["status"]
    data = await ctx.gateway.request("GET", "/v1/repairs", ctx.token, params=params)           # l'API borne la liste aux dossiers du client du jeton
    now = ctx.now()
    items = [_repair_row(r, now) for r in data.get("items", [])][: a.get("limit", 10)]
    return ToolOutput({"total": data.get("total"), "items": items}, _src("GET /v1/repairs", params, now), f"{data.get('total')} dossier(s)")


async def get_my_repair(ctx: ToolContext, a: dict) -> ToolOutput:
    ref = a["repair"].strip().lower().removeprefix("r-")
    rid = ref
    if not (len(ref) == 36 and ref.count("-") == 4):
        data = await ctx.gateway.request("GET", "/v1/repairs", ctx.token, params={"page_size": 100})
        hits = [r["id"] for r in data.get("items", []) if r["id"].lower().startswith(ref)]
        if len(hits) != 1:
            raise ToolError("référence de dossier ambiguë ou inconnue : précisez l'identifiant complet" if hits else "aucun de vos dossiers ne correspond à cette référence")
        rid = hits[0]
    r = await ctx.gateway.request("GET", f"/v1/repairs/{rid}", ctx.token)
    now = ctx.now()
    row = _repair_row(r, now)
    row["budget_eur"] = _euros(r.get("budget_cents"))
    row["proposals"] = [{"rank": p["rank"], "product": p["product_name"], "grade": p.get("grade"), "match_type": p.get("match_type"), "status": p["status"], "price_eur": _euros(p.get("price_cents"))}
                        for p in r.get("proposals", [])][:5]
    row["note"] = "accepter une proposition se fait dans la page du dossier : l'assistant ne réserve rien à votre place"
    return ToolOutput(row, _src("GET /v1/repairs/{id}", {"repair_id": rid}, now), f"dossier {row['ref']} : {r['status']}")


async def customer_search_help(ctx: ToolContext, a: dict) -> ToolOutput:
    hits = await ctx.corpus.retrieve(a["query"], ctx.roles, limit=3)                         # corpus filtré par RÔLE avant lecture : seuls les documents publics sont visibles d'un client
    return ToolOutput({"results": hits, "corpus_version": ctx.corpus.version}, {"api": "corpus public autorisé", "filters": {"roles": "client"}, "fetched_at": ctx.now().isoformat(), "corpus_version": ctx.corpus.version},
                      f"{len(hits)} extrait(s) public(s)")


async def prepare_repair_request(ctx: ToolContext, a: dict) -> ToolOutput:
    """Prépare une demande de réparation : VALIDE les champs et préremplit l'assistant de saisie. Rien n'est créé : le client relit et envoie lui-même."""
    missing, notes = [], []
    model = (a.get("equipment_model") or "").strip()
    symptom = (a.get("symptom") or "").strip()
    if not model:
        missing.append("modèle d'équipement")
    if not symptom:
        missing.append("symptôme observé")
    if model:
        models = await ctx.gateway.request("GET", "/v1/repairs/equipment-models", ctx.token)
        known = [m["model"] for m in models]
        exact = [m for m in known if m.casefold() == model.casefold()]
        if exact:
            model = exact[0]
        else:
            close = [m for m in known if model.casefold() in m.casefold() or m.casefold() in model.casefold()][:3]
            notes.append("modèle absent du catalogue de compatibilités" + (" ; modèles proches : " + ", ".join(close) if close else "") + " : la recherche automatique peut ne rien proposer")
    params = {k: v for k, v in {"equipment_model": model or None, "category": a.get("category"), "symptom": symptom[:300] or None, "budget_eur": a.get("budget_eur")}.items() if v not in (None, "")}
    out: dict[str, Any] = {"prefilled": params, "missing_required": missing, "notes": notes, "submitted": False,
                           "note": "demande NON envoyée : le client complète et valide dans l'assistant de saisie"}
    if params:
        res = await propose_ui_action(ctx, {"type": "prefill_draft", "route_id": "shop_repair_new", "params": params})
        out["action_id"] = res.data["action_id"]
    return ToolOutput(out, _src("GET /v1/repairs/equipment-models + assistant.ui_actions", {"fields": sorted(params)}, ctx.now()), "demande préparée, non envoyée" + (f" ; manque : {', '.join(missing)}" if missing else ""))


async def prepare_cart_line(ctx: ToolContext, a: dict) -> ToolOutput:
    """Prépare un ajout au panier : relit prix et disponibilité À L'INSTANT, ouvre la fiche avec la quantité. Rien n'est ajouté, réservé ni commandé : le client confirme sur la fiche."""
    qty = int(a.get("quantity", 1))
    p = await _public_product_full(ctx, a["product_id"])
    av, at = await _availability(ctx, [p["productId"]])
    view = _product_view(p, av.get(p["productId"]), at)
    status = view["availability"]["status"]
    avail_q = view["availability"].get("quantity_available")
    warnings = []
    if status == "OUT_OF_STOCK":
        warnings.append("référence indisponible : l'ajout ne sera pas possible")
    elif status == "UNKNOWN":
        warnings.append("disponibilité non lue : à vérifier sur la fiche")
    elif isinstance(avail_q, int) and qty > avail_q:
        warnings.append(f"quantité demandée ({qty}) supérieure à la disponibilité lue ({avail_q})")
    out = {"product": view, "quantity": qty, "warnings": warnings, "line_total_eur": round(view["price_eur"] * qty, 2) if view["price_eur"] is not None else None, "added_to_cart": False,
           "note": "rien n'est ajouté, réservé ni commandé ; prix et stock sont revérifiés par le serveur à la commande"}
    if status != "OUT_OF_STOCK":
        res = await propose_ui_action(ctx, {"type": "open_detail", "route_id": "shop_product", "params": {"product_id": p["productId"], "qty": qty}})
        out["action_id"] = res.data["action_id"]
    return ToolOutput(out, _src("POST /v1/catalog/graphql product + GET /v1/availability", {"product_id": p["productId"], "quantity": qty}, ctx.now()), "panier préparé, non modifié" + (f" ; {warnings[0]}" if warnings else ""))


# ---- registre --------------------------------------------------------------------------------------------------------------------------
def build_customer_registry() -> dict[str, ToolSpec]:
    S = lambda **kw: {"type": "object", "properties": kw.get("properties", {}), "required": kw.get("required", [])}
    int_id = {"type": "integer", "minimum": 1, "maximum": 999999999}
    reg = [
        ToolSpec("search_parts", "Cherche des pièces du catalogue public par référence, nom, catégorie, secteur ou modèle d'équipement. Renvoie prix, état, compatibilités validées et documentées, disponibilité lue.",
                 S(properties={"query": {"type": "string", "maxLength": 80}, "category": {"type": "string", "enum": ui_routes.CATEGORIES}, "sector": {"type": "string", "enum": ui_routes.SECTORS},
                               "equipment_model": {"type": "string", "maxLength": 80}}), CUSTOMER, customer_search_parts),
        ToolSpec("get_part", "Détail public d'une référence (prix, état, compatibilités, disponibilité).", S(properties={"product_id": int_id}, required=["product_id"]), CUSTOMER, customer_get_part),
        ToolSpec("explain_compatibility", "Dit, sans rien déduire, si une référence est compatible avec un modèle d'équipement : validée, documentée non validée, ou information manquante.",
                 S(properties={"product_id": int_id, "equipment_model": {"type": "string", "maxLength": 80}}, required=["product_id", "equipment_model"]), CUSTOMER, customer_explain_compatibility),
        ToolSpec("compare_offers", "Compare 2 à 5 références selon prix, état documenté et disponibilité lue (tableau calculé, aucun avis inventé).",
                 S(properties={"product_ids": {"type": "array", "items": int_id, "minItems": 2, "maxItems": 5}}, required=["product_ids"]), CUSTOMER, customer_compare_offers),
        ToolSpec("list_my_orders", "Liste MES commandes (celles du client connecté) avec l'explication de leur statut.",
                 S(properties={"status": {"type": "string", "enum": ORDER_STATUSES}, "limit": {"type": "integer", "minimum": 1, "maximum": 20}}), CUSTOMER, list_my_orders),
        ToolSpec("recommend_for_me", "Suggère des pièces à partir de MES dernières commandes payées (compatibles, en stock, avec la remise éventuelle).", S(properties={}), CUSTOMER, recommend_for_me),
        ToolSpec("get_my_order", "Détail d'UNE de mes commandes (numéro) : statut expliqué, lignes, ticket et suivi de livraison.", S(properties={"order_id": int_id}, required=["order_id"]), CUSTOMER, get_my_order),
        ToolSpec("list_my_repairs", "Liste MES demandes de réparation avec l'explication de leur statut.",
                 S(properties={"status": {"type": "string", "enum": REPAIR_STATUSES}, "limit": {"type": "integer", "minimum": 1, "maximum": 20}}), CUSTOMER, list_my_repairs),
        ToolSpec("get_my_repair", "Détail d'UNE de mes demandes de réparation (référence courte ou identifiant) : statut expliqué, propositions.", S(properties={"repair": {"type": "string", "maxLength": 40}}, required=["repair"]), CUSTOMER, get_my_repair),
        ToolSpec("search_help_documents", "Cherche dans l'aide publique de ReLoop (fonctionnement, commande, réparation, compatibilité). Cite l'identifiant et la version du document.",
                 S(properties={"query": {"type": "string", "maxLength": 200}}, required=["query"]), CUSTOMER, customer_search_help),
        ToolSpec("prepare_repair_request", "Prépare (sans l'envoyer) une demande de réparation : valide le modèle et les champs, signale ce qui manque, préremplit l'assistant de saisie.",
                 S(properties={"equipment_model": {"type": "string", "maxLength": 80}, "category": {"type": "string", "enum": ui_routes.CATEGORIES}, "symptom": {"type": "string", "maxLength": 300},
                               "budget_eur": {"type": "number", "minimum": 0, "maximum": 200000}}), CUSTOMER, prepare_repair_request),
        ToolSpec("prepare_cart_line", "Prépare (sans l'ajouter) une ligne de panier : relit prix et disponibilité et ouvre la fiche avec la quantité.",
                 S(properties={"product_id": int_id, "quantity": {"type": "integer", "minimum": 1, "maximum": 99}}, required=["product_id"]), CUSTOMER, prepare_cart_line),
        ToolSpec("propose_ui_action", "Propose d'ouvrir une page de la boutique (catalogue filtré, fiche, panier, commandes, dossiers). route_id parmi les routes autorisées ; jamais d'URL.",
                 S(properties={"type": {"type": "string", "enum": ui_routes.ACTION_TYPES}, "route_id": {"type": "string", "enum": [r for r, v in ui_routes.ROUTES.items() if v.roles == ui_routes.CUSTOMER]},
                               "params": {"type": "object"}}, required=["type", "route_id"]), CUSTOMER, propose_ui_action, writes=True),
    ]
    return {t.name: t for t in reg}

"""Registre d'OUTILS typés de l'assistant (un seul registre pour Azure et le local). Aucun outil SQL arbitraire, aucun accès administratif global.

Garanties :
  - les outils exposés au modèle sont FILTRÉS par les rôles de l'utilisateur AVANT l'appel (un rôle sans droit ne voit même pas l'outil) ;
  - chaque appel est revalidé (schéma d'arguments strict : propriétés inattendues refusées) puis exécuté AVEC LE JETON DE L'UTILISATEUR vers la passerelle : droits et contrôle d'objet de l'API,
    jamais une identité technique plus large ; un résultat interdit n'est donc jamais récupéré puis masqué ;
  - les sorties sont BORNÉES, datées (`fetched_at`) et portent leurs filtres effectifs ; elles sont montrées au modèle comme des DONNÉES NON FIABLES, jamais comme des instructions ;
  - « aujourd'hui » et les périodes sont résolus ICI en Europe/Paris, puis transmis en UTC : le modèle ne fournit jamais de dates ;
  - les écritures (brouillon d'achat, action d'interface) sont idempotentes : clé dérivée de la tâche et des arguments, donc un rejeu après bascule de fournisseur ne refait rien.
"""
from __future__ import annotations

import hashlib
import json
import re
import uuid
import time
from dataclasses import dataclass, field
from datetime import datetime, time as dtime, timedelta, timezone
from typing import Any, Awaitable, Callable
from zoneinfo import ZoneInfo

from ..clients.gateway import Gateway
from ..exceptions import ToolDenied, ToolError
from ..security import KNOWN_ROLES
from . import proposals as P
from . import ui_routes
from .docs import Corpus

PARIS = ZoneInfo("Europe/Paris")
STAFF = ui_routes.STAFF


@dataclass
class ToolOutput:
    data: Any
    source: dict[str, Any]
    summary: str


@dataclass
class ToolContext:
    sub: str
    username: str
    roles: frozenset[str]
    token: str
    gateway: Gateway
    corpus: Corpus
    repo: Any
    conversation_id: str
    task_id: str
    settings: Any
    now: Callable[[], datetime] = field(default=lambda: datetime.now(timezone.utc))
    lang: str = "fr"                     # langue de la réponse décidée par le code : la recherche documentaire lit l'édition correspondante


# ---- aides ----------------------------------------------------------------------------------------------------------------------------
def period_bounds(period: str, now: datetime) -> tuple[datetime, datetime, str]:
    """Bornes UTC d'une période exprimée en jour civil Europe/Paris. Renvoie (début, fin, libellé)."""
    local = now.astimezone(PARIS)
    start_today = datetime.combine(local.date(), dtime.min, tzinfo=PARIS)
    if period == "today":
        s, e, label = start_today, start_today + timedelta(days=1), "aujourd'hui (Europe/Paris)"
    elif period == "yesterday":
        s, e, label = start_today - timedelta(days=1), start_today, "hier (Europe/Paris)"
    elif period == "7d":
        s, e, label = start_today - timedelta(days=6), start_today + timedelta(days=1), "7 derniers jours"
    elif period == "30d":
        s, e, label = start_today - timedelta(days=29), start_today + timedelta(days=1), "30 derniers jours"
    else:
        raise ToolError("période inconnue")
    return s.astimezone(timezone.utc), e.astimezone(timezone.utc), label


def _euros(cents: Any) -> float | None:
    return round(cents / 100, 2) if isinstance(cents, (int, float)) else None


def _short(uid: str) -> str:
    return uid.split("-")[0]


_NUMERIC_LITERAL = re.compile(r"-?\d+(\.\d+)?")


def _validate_args(schema: dict, args: dict) -> dict:
    """Validation stricte : propriétés inattendues refusées, types, énumérations, bornes. Renvoie les arguments normalisés."""
    props = schema.get("properties", {})
    extra = set(args) - set(props)
    if extra:
        raise ToolError(f"argument(s) non autorisé(s) : {', '.join(sorted(extra))}")
    out: dict[str, Any] = {}
    for name, spec in props.items():
        if name not in args or args[name] is None:
            if name in schema.get("required", []):
                raise ToolError(f"argument requis : {name}")
            continue
        v, t = args[name], spec.get("type")
        if t in ("integer", "number") and isinstance(v, str) and _NUMERIC_LITERAL.fullmatch(v.strip()):
            v = float(v) if "." in v else int(v)          # le petit modèle local écrit parfois « 3000 » (texte) pour 3000 : lecture tolérante d'un littéral numérique SEUL, jamais « 3000 euros »
        if t == "string":
            if not isinstance(v, str) or len(v) > spec.get("maxLength", 200):
                raise ToolError(f"{name} : texte invalide")
        elif t == "integer":
            if isinstance(v, bool) or not isinstance(v, (int, float)) or int(v) != v:
                raise ToolError(f"{name} : entier attendu")
            v = int(v)
        elif t == "number":
            if isinstance(v, bool) or not isinstance(v, (int, float)):
                raise ToolError(f"{name} : nombre attendu")
        elif t == "boolean":
            if not isinstance(v, bool):
                raise ToolError(f"{name} : booléen attendu")
        elif t == "object":
            if not isinstance(v, dict):
                raise ToolError(f"{name} : objet attendu")
        if "enum" in spec and v not in spec["enum"]:
            raise ToolError(f"{name} doit valoir {', '.join(map(str, spec['enum']))}")
        if "minimum" in spec and v < spec["minimum"] or "maximum" in spec and v > spec["maximum"]:
            raise ToolError(f"{name} hors limites")
        out[name] = v
    return out


def _bound(data: Any, max_chars: int) -> Any:
    s = json.dumps(data, ensure_ascii=False)
    if len(s) <= max_chars:
        return data
    if isinstance(data, dict) and isinstance(data.get("items"), list):
        items = list(data["items"])
        while items and len(json.dumps({**data, "items": items}, ensure_ascii=False)) > max_chars:
            items.pop()
        return {**data, "items": items, "truncated": True}
    return {"truncated": True, "note": "résultat trop long, tronqué"}


@dataclass
class ToolSpec:
    name: str
    description: str
    parameters: dict[str, Any]
    roles: frozenset[str]
    handler: Callable[[ToolContext, dict[str, Any]], Awaitable[ToolOutput]]
    writes: bool = False

    def allowed(self, roles: frozenset[str] | set[str]) -> bool:
        return bool(self.roles & set(roles))

    def declaration(self) -> dict[str, Any]:
        return {"type": "function", "function": {"name": self.name, "description": self.description, "parameters": self.parameters}}


def _src(api: str, filters: dict[str, Any], now: datetime) -> dict[str, Any]:
    return {"api": api, "filters": filters, "fetched_at": now.isoformat()}


# ---- outils de lecture --------------------------------------------------------------------------------------------------------------
async def list_repairs(ctx: ToolContext, a: dict) -> ToolOutput:
    params: dict[str, Any] = {"page_size": 100}
    if a.get("status"):
        params["status"] = a["status"]
    data = await ctx.gateway.request("GET", "/v1/repairs", ctx.token, params=params)
    now = ctx.now()
    items = []
    for r in data.get("items", []):
        created = datetime.fromisoformat(r["created_at"].replace("Z", "+00:00"))
        age = (now - created).days
        if a.get("category") and r.get("category") != a["category"]:
            continue
        if a.get("older_than_days") is not None and age < a["older_than_days"]:
            continue
        items.append({"ref": _short(r["id"]), "id": r["id"], "equipment_model": r["equipment_model"], "category": r.get("category"), "status": r["status"], "age_days": age,
                      "budget_eur": _euros(r.get("budget_cents")), "symptom": (r.get("symptom") or "")[:120]})
    items.sort(key=lambda x: -x["age_days"])
    limit = a.get("limit", 10)
    out = {"total_matching": len(items), "items": items[:limit], "api_total": data.get("total")}
    return ToolOutput(out, _src("GET /v1/repairs", {k: v for k, v in a.items() if v is not None}, now), f"{len(items)} dossier(s) correspondant(s)")


async def _resolve_repair(ctx: ToolContext, ref: str) -> str:
    ref = ref.strip().lower().removeprefix("r-")
    if len(ref) == 36 and ref.count("-") == 4:
        return ref
    data = await ctx.gateway.request("GET", "/v1/repairs", ctx.token, params={"page_size": 100})
    hits = [r["id"] for r in data.get("items", []) if r["id"].lower().startswith(ref)]
    if len(hits) != 1:
        raise ToolError("référence de dossier ambiguë ou inconnue : précisez l'identifiant complet" if hits else "aucun dossier accessible ne correspond à cette référence")
    return hits[0]


async def get_repair(ctx: ToolContext, a: dict) -> ToolOutput:
    rid = await _resolve_repair(ctx, a["repair"])
    r = await ctx.gateway.request("GET", f"/v1/repairs/{rid}", ctx.token)
    now = ctx.now()
    extra = list(r.get("additional_categories") or [])
    scope = "pièce principale : recherche automatique et réservation ; " + (f"pièces complémentaires {', '.join(extra)} : gérées par l'atelier via le plan d'achats multi-pièces (outil get_repair_procurement)" if extra else "aucune pièce complémentaire")
    out = {"id": r["id"], "ref": _short(r["id"]), "status": r["status"], "equipment_model": r["equipment_model"], "category": r.get("category"), "main_part_category": r.get("category"),
           "additional_categories": extra, "symptom": (r.get("symptom") or "")[:300], "budget_eur": _euros(r.get("budget_cents")), "created_at": r["created_at"], "parts_scope": scope,
           "proposals": [{"rank": p["rank"], "product": p["product_name"], "grade": p["grade"], "score": p["score"], "match_type": p["match_type"], "status": p["status"],
                          "price_eur": _euros(p["price_cents"])} for p in r.get("proposals", [])][:5],
           "excluded_count": len(r.get("excluded", []))}
    return ToolOutput(out, _src("GET /v1/repairs/{id}", {"repair_id": rid}, now), f"dossier {out['ref']} : {r['status']}" + (f", complémentaires {', '.join(extra)}" if extra else ""))


async def list_orders(ctx: ToolContext, a: dict) -> ToolOutput:
    now = ctx.now()
    params: dict[str, Any] = {"page_size": min(a.get("limit", 10), 50), "sort": "created_desc"}
    label = "toutes dates"
    if a.get("status"):
        params["status"] = a["status"]
    if a.get("period"):
        s, e, label = period_bounds(a["period"], now)
        params["from"], params["to"] = s.isoformat().replace("+00:00", "Z"), e.isoformat().replace("+00:00", "Z")
    data = await ctx.gateway.request("GET", "/v1/orders", ctx.token, params=params)
    items = [{"id": o["id"], "status": o["status"], "total_eur": _euros(o.get("total_cents")), "currency": o.get("currency"), "created_at": o["created_at"]} for o in data.get("items", [])]
    out = {"total": data.get("total"), "period": label, "items": items}
    return ToolOutput(out, _src("GET /v1/orders", {k: v for k, v in params.items() if k not in ("sort",)}, now), f"{data.get('total')} commande(s), {label}")


async def get_inventory(ctx: ToolContext, a: dict) -> ToolOutput:
    params: dict[str, Any] = {"page_size": min(a.get("limit", 10), 50)}
    if a.get("low_only"):
        params["low_only"] = "true"
    if a.get("product_id"):
        params["product_id"] = a["product_id"]
    data = await ctx.gateway.request("GET", "/v1/inventory", ctx.token, params=params)
    now = ctx.now()
    items = [{k: l.get(k) for k in ("product_id", "warehouse_id", "quantity_on_hand", "quantity_reserved", "quantity_available", "reorder_threshold") if k in l} for l in data.get("items", [])]
    return ToolOutput({"total": data.get("total"), "items": items}, _src("GET /v1/inventory", params, now), f"{data.get('total')} ligne(s) de stock")


SEARCH_QUERY = """query($f: ProductFilter, $p: Int!, $n: Int!){ products(filter: $f, sort: NAME_ASC, page: $p, pageSize: $n){ total items{ productId sku name category priceCents currency condition
  compatibility{ equipmentModel validated } } } }"""


async def search_parts(ctx: ToolContext, a: dict) -> ToolOutput:
    f: dict[str, Any] = {"lifecycle": "PUBLISHED", "status": "ACTIVE"}
    if a.get("query"):
        f["search"] = a["query"]
    if a.get("category"):
        f["category"] = a["category"]
    body = await ctx.gateway.request("POST", "/v1/catalog/graphql", ctx.token, json_body={"query": SEARCH_QUERY, "variables": {"f": f, "p": 1, "n": 5}})
    if body.get("errors"):
        raise ToolError("le catalogue a refusé la requête")
    d = body["data"]["products"]
    now = ctx.now()
    items = [{"product_id": p["productId"], "sku": p["sku"], "name": p["name"], "category": p["category"], "price_eur": _euros(p["priceCents"]), "condition": p.get("condition"),
              "validated_models": [c["equipmentModel"] for c in p.get("compatibility", []) if c.get("validated")][:5]} for p in d["items"]]
    return ToolOutput({"total": d["total"], "items": items}, _src("POST /v1/catalog/graphql products", {k: v for k, v in f.items() if k not in ("lifecycle", "status")}, now), f"{d['total']} référence(s)")


PLAN_BUDGET_MAX_CENTS = 20_000_000          # plafond du calcul côté repairs-service (200 000 €)


async def _plan(ctx: ToolContext, cents: int, parts: str) -> dict:
    """Plan d'achats sous budget : `multi` = toutes les pièces d'un dossier (principale + complémentaires, stock partagé) ; `single` = pièce principale seulement (ancien comportement)."""
    return await ctx.gateway.request("GET", "/v1/repairs/recommendations/purchases", ctx.token, params={"budget_cents": cents, "parts": parts})


def _purchase_view(plan: dict, limit: int = 10) -> list[dict]:
    return [{"sku": l["sku"], "name": l["name"], "quantity": l["quantity"], "unit_eur": _euros(l["unit_cost_cents"]), "total_eur": _euros(l["total_cents"]), "compatibility_validated": l["compatibility_validated"],
             "dossiers": [{"ref": _short(c["demand_id"]), "part": c.get("part_category")} for c in l.get("covers", [])][:6]} for l in plan["lines"]][:limit]


def _covered_view(plan: dict, limit: int = 10) -> list[dict]:
    """Pièces DÉJÀ couvertes par le stock, par dossier : elles ne sont jamais des achats. Plan multi : par pièce ; plan single : dossiers servis par le stock."""
    out = []
    for d in plan.get("dossiers", []):
        if d["status"] != "FUNDED":
            continue
        stock_parts = [{"category": p["category"], "sku": p["sku"]} for p in d["parts"] if p["coverage"] == "STOCK"]
        if stock_parts:
            out.append({"dossier": _short(d["demand_id"]), "model": d["equipment_model"], "parts_from_stock": stock_parts, "all_parts_from_stock": all(p["coverage"] == "STOCK" for p in d["parts"])})
    if not plan.get("dossiers"):
        out = [{"dossier": _short(s["demand_id"]), "parts_from_stock": [{"sku": s["sku"]}], "all_parts_from_stock": True} for s in plan.get("served_by_current_stock", [])]
    return out[:limit]


async def get_purchase_plan(ctx: ToolContext, a: dict) -> ToolOutput:
    cents = int(round(a["budget_eur"] * 100))
    parts = a.get("parts", "multi")
    data = await _plan(ctx, cents, parts)
    now = ctx.now()
    out = {"mode": parts, "budget_eur": a["budget_eur"], "requests_considered": data["requests_considered"], "requests_unblocked": data["requests_unblocked"], "estimated_total_eur": _euros(data["estimated_total_cents"]),
           "lines": _purchase_view(data), "already_covered_by_stock": _covered_view(data), "unfunded": len(data["unfunded"]), "uncoverable": len(data["uncoverable"]), "hypotheses": data["hypotheses"][:2],
           "reading": "« lines » = ACHATS proposés ; « already_covered_by_stock » = pièces déjà couvertes (aucun achat) ; aucun brouillon n'existe tant que prepare_purchase_proposal n'a pas été appelé"}
    return ToolOutput(out, _src("GET /v1/repairs/recommendations/purchases", {"budget_cents": cents, "parts": parts}, now),
                      f"plan {parts} : {data['requests_unblocked']} dossier(s) débloqué(s) pour {_euros(data['estimated_total_cents'])} €, {len(out['already_covered_by_stock'])} dossier(s) avec pièces déjà en stock")


async def get_repair_procurement(ctx: ToolContext, a: dict) -> ToolOutput:
    """Approvisionnement d'UN dossier : ses pièces (principale + complémentaires), ce que le stock couvre, ce que le plan multi-pièces propose d'ACHETER, et l'état des brouillons qui le contiennent."""
    rid = await _resolve_repair(ctx, a["repair"])
    r = await ctx.gateway.request("GET", f"/v1/repairs/{rid}", ctx.token)
    plan = await _plan(ctx, PLAN_BUDGET_MAX_CENTS, "multi")
    now = ctx.now()
    dos = next((d for d in plan.get("dossiers", []) if d["demand_id"] == rid), None)
    unc = next((u["reason"] for u in plan.get("uncoverable", []) if u["demand_id"] == rid), None)
    extra = list(r.get("additional_categories") or [])
    cov_label = {"STOCK": "déjà couverte par le stock (aucun achat)", "PURCHASE": "à ACHETER (ligne du plan)", None: "non retenue par le plan"}
    parts = [{"role": "principale" if i == 0 else "complémentaire", "category": p["category"], "sku": p["sku"], "coverage": p["coverage"] or "NON_RETENUE", "coverage_label": cov_label[p["coverage"]],
              "quantity_to_buy": p["to_buy"], "unit_eur": _euros(p["unit_cost_cents"])} for i, p in enumerate(dos["parts"])] if dos else []
    mine = [l for l in plan["lines"] if any(c["demand_id"] == rid for c in l.get("covers", []))]
    drafts = []
    for row in await ctx.repo.proposals_for_demand(rid):
        c = row["content"] or {}
        drafts.append({"proposal_id": row["id"], "status": row["status"], "mode": c.get("parts_mode", "single"), "lines_for_dossier": [{"sku": l["sku"], "quantity": l["quantity"]} for l in c.get("lines", []) if rid in l.get("demands", [])],
                       "incomplete": rid in P.incomplete_dossiers(c)})
    best = next((x for x in r.get("proposals", []) if x.get("status") in ("PROPOSED", "ACCEPTED")), None)
    out = {"dossier": _short(rid), "status": r["status"], "equipment_model": r["equipment_model"], "best_proposal": ({"product": best["product_name"], "grade": best["grade"], "score": best["score"], "price_eur": _euros(best["price_cents"])} if best else None),
           "main_part_category": r.get("category"), "additional_categories": extra, "plan_status": (dos or {}).get("status", "UNCOVERABLE" if unc else "NOT_IN_PLAN"),
           "uncoverable_reason": unc, "parts": parts,
           "purchases_proposed": [{"sku": l["sku"], "part": next((c.get("part_category") for c in l["covers"] if c["demand_id"] == rid), None), "total_eur": _euros(l["unit_cost_cents"])} for l in mine],
           "already_covered_by_stock": [p for p in parts if p["coverage"] == "STOCK"], "drafts": drafts[:3],
           "reading": "distingue : pièces déjà couvertes (STOCK, aucun achat), achats proposés (PURCHASE, calcul multi-pièces) et brouillons existants (statut) ; un brouillon n'est PAS une commande"}
    return ToolOutput(out, _src("GET /v1/repairs/{id} + GET /v1/repairs/recommendations/purchases?parts=multi + assistant.purchase_proposals", {"repair_id": rid}, now),
                      f"dossier {_short(rid)} : {len([p for p in parts if p['coverage'] == 'STOCK'])} pièce(s) en stock, {len(mine)} achat(s) proposé(s), {len(drafts)} brouillon(s)")


async def search_authorized_documents(ctx: ToolContext, a: dict) -> ToolOutput:
    hits = await ctx.corpus.retrieve(a["query"], ctx.roles, limit=3, lang=ctx.lang)
    now = ctx.now()
    note = None if ctx.corpus.available else "corpus documentaire indisponible : aucune source ne peut être citée"
    return ToolOutput({"results": hits, "corpus_version": ctx.corpus.version, "note": note}, _src("corpus local autorisé", {"roles": "selon l'utilisateur", "corpus_version": ctx.corpus.version}, now), f"{len(hits)} extrait(s)")


# ---- outils d'écriture (idempotents) -----------------------------------------------------------------------------------------------
def _key(ctx: ToolContext, name: str, args: dict) -> str:
    return hashlib.sha256(f"{ctx.task_id}|{name}|{json.dumps(args, sort_keys=True, ensure_ascii=False)}".encode()).hexdigest()


def _uuid_or_none(v: Any) -> str | None:
    """Création par l'API directe (sans tâche de chat) : l'identifiant de tâche est une clé synthétique, pas un UUID -> pas de lien vers une tâche."""
    try:
        return str(uuid.UUID(str(v)))
    except ValueError:
        return None


async def prepare_purchase_proposal(ctx: ToolContext, a: dict) -> ToolOutput:
    cents = int(round(a["budget_eur"] * 100))
    parts = a.get("parts", "multi")
    plan = await _plan(ctx, cents, parts)
    content = P.canonical_multi(cents, plan) if parts == "multi" else P.canonical(cents, plan["lines"])
    row = await ctx.repo.create_proposal(ctx.sub, content, plan, _key(ctx, "prepare_purchase_proposal", {"budget_eur": a["budget_eur"], "parts": parts}), ctx.settings.proposal_ttl_hours, _uuid_or_none(ctx.task_id))
    now = ctx.now()
    out = {"proposal_id": row["id"], "status": row["status"], "version": row["version"], "content_hash": row["content_hash"], "total_eur": _euros(content["total_cents"]), "lines": len(content["lines"]),
           "mode": parts, "requests_unblocked": plan["requests_unblocked"], "supplier": "SIMULATED (aucun envoi réel)", "already_existed": not row["created"], "expires_at": row["expires_at"],
           "purchases": [{"sku": l["sku"], "quantity": l["quantity"], "total_eur": _euros(l["quantity"] * l["unit_cost_cents"]), "dossiers": [_short(d) for d in l["demands"]][:6]} for l in content["lines"]][:10],
           "already_covered_by_stock": _covered_view(plan),
           "reading": "le brouillon contient les ACHATS ; les pièces déjà en stock sont listées à part ; il est au statut indiqué (DRAFT = pas encore soumis) et n'est ni approuvé ni exécuté",
           "next_step": "propose_ui_action avec route_id=procurement_draft pour montrer le brouillon ; seul un administrateur (autre que le créateur) peut l'approuver"}
    return ToolOutput(out, _src("assistant.purchase_proposals + GET /v1/repairs/recommendations/purchases", {"budget_cents": cents, "parts": parts}, now), f"brouillon {row['id'][:8]} ({row['status']}, mode {parts})")


async def _public_product(ctx: ToolContext, product_id: int) -> dict:
    """Vérifie qu'une référence existe ET est proposée à la vente (publiée, active) : un client ne peut viser que du catalogue public."""
    body = await ctx.gateway.request("POST", "/v1/catalog/graphql", ctx.token,
                                     json_body={"query": "query($id: Int!){ product(productId: $id){ productId lifecycle status } }", "variables": {"id": int(product_id)}})
    p = (body.get("data") or {}).get("product") if not body.get("errors") else None
    if not p or p.get("lifecycle") != "PUBLISHED" or p.get("status") != "ACTIVE":
        raise ToolError("référence introuvable ou non proposée à la vente")
    return p


async def propose_ui_action(ctx: ToolContext, a: dict) -> ToolOutput:
    try:
        params = ui_routes.validate(a["type"], a["route_id"], a.get("params"), ctx.roles)
    except ui_routes.UiActionError as e:
        raise ToolError(f"action refusée ({e.code}) : {e.message}") from e
    route = ui_routes.ROUTES[a["route_id"]]
    if route.object_param:                       # le serveur vérifie l'objet avec le jeton de l'utilisateur (jamais sur la foi du modèle)
        oid = params[route.object_param]
        kind = route.object_kind
        if kind == "repair":
            await ctx.gateway.request("GET", f"/v1/repairs/{oid}", ctx.token)
        elif kind == "order":
            await ctx.gateway.request("GET", f"/v1/orders/{oid}", ctx.token)         # un client ne peut viser que SA commande (404 sinon)
        elif kind == "product":
            await _public_product(ctx, int(oid))                                        # produit publié et actif, sinon refus
        else:
            if await ctx.repo.get_proposal(oid) is None:
                raise ToolError("brouillon introuvable")
    row = await ctx.repo.create_ui_action(ctx.conversation_id, ctx.task_id, ctx.sub, a["type"], a["route_id"], params, _key(ctx, "propose_ui_action", {"t": a["type"], "r": a["route_id"], "p": params}), ctx.settings.action_ttl_seconds)
    out = {"action_id": row["action_id"], "type": row["type"], "route_id": row["route_id"], "params": row["params"], "state": row["state"], "expires_at": row["expires_at"],
           "note": "l'action est AUTORISÉE ; elle n'est exécutée qu'après l'accusé de l'interface : ne pas affirmer que la page est ouverte"}
    return ToolOutput(out, _src("assistant.ui_actions", {"route_id": a["route_id"]}, ctx.now()), f"action {a['type']} → {a['route_id']} autorisée")


# ---- registre --------------------------------------------------------------------------------------------------------------------------
ENUM_CAT = ui_routes.CATEGORIES


# ---- rapports et analyses (calculs déterministes ; le modèle n'explique que le résultat) ----------------------------------------------
REPORT_ROLES = frozenset({"admin", "analyst", "logistics", "sales", "catalog_manager"})


def _report_out(rep: dict, summary_prefix: str) -> ToolOutput:
    from . import reporting
    secs = rep.get("sections", {})
    bits = []
    if "orders" in secs:
        o = secs["orders"]
        bits.append(f"{o['orders_total']} commande(s), CA {o['revenue_eur']} €, {o['payments_declined']} paiement(s) refusé(s)")
    if "repairs" in secs:
        bits.append(f"{secs['repairs']['blocked_count']} dossier(s) bloqué(s)")
    if "low_stock" in secs:
        bits.append(f"{secs['low_stock']['lines_below_threshold']} ligne(s) sous seuil")
    for u in rep.get("unavailable", []):
        bits.append(f"{u['section']} INDISPONIBLE")
    data = {k: rep.get(k) for k in ("id", "kind", "title", "period", "filters", "sections", "sources", "unavailable", "complete", "generated_at", "files")}
    data["suggested_actions"] = rep.get("suggested_actions") or reporting.draft_actions(rep)
    return ToolOutput(data, {"api": "assistant.reports" if rep.get("id") else "assistant.report-calculation", "filters": rep.get("filters", {}), "fetched_at": rep["generated_at"]},
                      f"{summary_prefix} {rep['period']['label']} : " + "; ".join(bits))


async def get_activity_summary(ctx: ToolContext, a: dict) -> ToolOutput:
    """Synthèse commandes / paiements refusés / dossiers bloqués : calcul sans enregistrement."""
    from . import reporting
    rep = await reporting.build_report(ctx.gateway, ctx.token, "on_demand", a.get("period", "7d"), ctx.now(), None, sections=("orders", "repairs"))
    return _report_out(rep, "Synthèse")


async def analyze_low_stock(ctx: ToolContext, a: dict) -> ToolOutput:
    """Références sous leur seuil et plan de réapprovisionnement PROPOSÉ (intention d'achat, jamais une quantité physique)."""
    from . import reporting
    rep = await reporting.build_report(ctx.gateway, ctx.token, "on_demand", "today", ctx.now(), None, sections=("low_stock",))
    return _report_out(rep, "Analyse du stock")


async def generate_report(ctx: ToolContext, a: dict) -> ToolOutput:
    """Génère ET enregistre un rapport (JSON/CSV/Markdown/XLSX relus). Même période + mêmes filtres = même rapport, régénéré."""
    from . import exports, report_service
    fmts = exports.FORMATS if a.get("formats", "all") == "all" else (a["formats"],)
    kind = a.get("kind", "on_demand")
    rep = await report_service.generate_and_store(ctx.gateway, ctx.repo, ctx.sub, ctx.token, kind, a.get("period") if kind == "on_demand" else None,
                                                  formats=fmts, correlation_id=ctx.task_id, now=ctx.now())
    return _report_out(rep, "Rapport enregistré,")


async def _receipt_status(ctx: ToolContext, a: dict) -> ToolOutput:
    from .receipt_intent import get_receipt_status
    return await get_receipt_status(ctx, a)


def build_registry() -> dict[str, ToolSpec]:
    S = lambda **kw: {"type": "object", "properties": kw.get("properties", {}), "required": kw.get("required", [])}
    reg = [
        ToolSpec("list_repairs", "Liste les demandes de réparation accessibles à l'utilisateur, avec filtres (statut, catégorie, ancienneté en jours). Trie par ancienneté décroissante.",
                 S(properties={"status": {"type": "string", "enum": ui_routes.REPAIR_STATUSES}, "category": {"type": "string", "enum": ENUM_CAT}, "older_than_days": {"type": "integer", "minimum": 0, "maximum": 365},
                               "limit": {"type": "integer", "minimum": 1, "maximum": 20}}), frozenset({"admin", "sales", "logistics", "analyst"}), list_repairs),
        ToolSpec("get_repair", "Détail d'une demande de réparation : statut, modèle d'équipement, pièce principale et catégories complémentaires, propositions de pièces, écartés. À utiliser pour « quel est le statut / le modèle / les propositions du dossier X ». `repair` = identifiant complet ou ses 8 premiers caractères (ex. « 3f2a9c1d »).",
                 S(properties={"repair": {"type": "string", "maxLength": 40}}, required=["repair"]), frozenset({"admin", "sales", "logistics", "analyst"}), get_repair),
        ToolSpec("list_orders", "Liste les commandes, filtrées par statut et par période (today, yesterday, 7d, 30d : jours civils Europe/Paris). Ne fournis jamais de dates.",
                 S(properties={"status": {"type": "string", "enum": ui_routes.ORDER_STATUSES}, "period": {"type": "string", "enum": ui_routes.PERIODS}, "limit": {"type": "integer", "minimum": 1, "maximum": 50}}),
                 frozenset({"admin", "analyst", "logistics", "sales"}), list_orders),
        ToolSpec("get_inventory", "Lignes de stock (physique, réservé, disponible). low_only=true pour les références sous leur seuil.",
                 S(properties={"low_only": {"type": "boolean"}, "product_id": {"type": "integer", "minimum": 1}, "limit": {"type": "integer", "minimum": 1, "maximum": 50}}),
                 frozenset({"admin", "catalog_manager", "analyst", "logistics"}), get_inventory),
        ToolSpec("search_parts", "Recherche des références du catalogue (nom, catégorie) : prix, état, modèles d'équipement dont la compatibilité est VALIDÉE.",
                 S(properties={"query": {"type": "string", "maxLength": 80}, "category": {"type": "string", "enum": ENUM_CAT}}), STAFF, search_parts),
        ToolSpec("get_purchase_plan", "Calcule le plan d'achats sous budget (euros) MULTI-PIÈCES : un dossier n'est compté que si toutes ses pièces (principale + complémentaires) sont couvertes ; distingue les ACHATS proposés et les pièces DÉJÀ en stock ; lecture seule.",
                 S(properties={"budget_eur": {"type": "number", "minimum": 0, "maximum": 200000}, "parts": {"type": "string", "enum": ["multi", "single"]}}, required=["budget_eur"]), frozenset({"admin", "sales", "logistics", "analyst"}), get_purchase_plan),
        ToolSpec("get_repair_procurement", "UNIQUEMENT pour une question d'APPROVISIONNEMENT sur UN dossier (pièces déjà en stock, achats à faire, brouillon d'achat) : pièce principale et complémentaires, couverture stock/achat, état des brouillons. Pour le simple statut, le modèle ou les propositions d'un dossier, utilise get_repair. `repair` = identifiant complet ou ses 8 premiers caractères.",
                 S(properties={"repair": {"type": "string", "maxLength": 40}}, required=["repair"]), frozenset({"admin", "sales", "logistics", "analyst"}), get_repair_procurement),
        ToolSpec("search_authorized_documents", "Cherche dans les procédures et fiches que l'utilisateur a le droit de lire ; renvoie identifiant, version, section et extrait.",
                 S(properties={"query": {"type": "string", "maxLength": 200}}, required=["query"]), STAFF, search_authorized_documents),
        ToolSpec("prepare_purchase_proposal", "Crée un BROUILLON d'achat (fournisseur simulé) à partir du plan sous budget MULTI-PIÈCES (toutes les pièces de chaque dossier ; les pièces déjà en stock ne sont pas des achats). N'exécute rien : l'approbation par un administrateur est requise.",
                 S(properties={"budget_eur": {"type": "number", "minimum": 1, "maximum": 200000}, "parts": {"type": "string", "enum": ["multi", "single"]}}, required=["budget_eur"]), P.CREATOR_ROLES, prepare_purchase_proposal, writes=True),
        ToolSpec("get_activity_summary", "Synthèse CALCULÉE (pas estimée) des commandes, paiements refusés et dossiers bloqués sur une période (today, yesterday, 7d, 30d : jours civils Europe/Paris). Les sections dont la source est indisponible sont déclarées, jamais comptées à zéro.",
                 S(properties={"period": {"type": "string", "enum": ui_routes.PERIODS}}), REPORT_ROLES, get_activity_summary),
        ToolSpec("analyze_low_stock", "Références sous leur seuil de réapprovisionnement et plan de réapprovisionnement PROPOSÉ (intention d'achat à valider, aucune quantité physique créée). Lecture seule.",
                 S(properties={}), frozenset({"admin", "catalog_manager", "analyst", "logistics"}), analyze_low_stock),
        ToolSpec("generate_report", "Génère et ENREGISTRE un rapport journalier (veille), hebdomadaire (7 jours civils précédents) ou à la demande (period) avec exports vérifiés. Ne l'envoie à personne.",
                 S(properties={"kind": {"type": "string", "enum": ["daily", "weekly", "on_demand"]}, "period": {"type": "string", "enum": ui_routes.PERIODS}, "formats": {"type": "string", "enum": ["all", "json", "csv", "md", "xlsx"]}}),
                 REPORT_ROLES, generate_report, writes=True),
        ToolSpec("get_receipt_status", "État et bilan (lignes valides, en attente, rejetées, appliquées ; quantités calculées par le code) d'un lot de RÉCEPTION de stock, désigné par la référence de son document. Lecture seule : n'écrit rien dans le stock.",
                 S(properties={"receipt_ref": {"type": "string", "maxLength": 80}}, required=["receipt_ref"]), frozenset({"admin", "logistics", "analyst"}), _receipt_status),
        ToolSpec("propose_ui_action", "Propose une action d'interface structurée (ouvrir une page, appliquer des filtres, ouvrir un dossier ou un brouillon). route_id parmi les routes autorisées ; jamais d'URL.",
                 S(properties={"type": {"type": "string", "enum": ui_routes.ACTION_TYPES}, "route_id": {"type": "string", "enum": [r for r, v in ui_routes.ROUTES.items() if v.roles != ui_routes.CUSTOMER]}, "params": {"type": "object"}}, required=["type", "route_id"]),
                 STAFF, propose_ui_action, writes=True),
    ]
    return {t.name: t for t in reg}


async def execute(ctx: ToolContext, spec: ToolSpec, raw_args: dict[str, Any]) -> tuple[str, ToolOutput | None, str]:
    """Exécute un outil : (statut, sortie, message). Statut : ok | denied | error. Les droits sont revérifiés ici (le filtrage d'exposition ne suffit pas)."""
    if not spec.allowed(ctx.roles):
        return "denied", None, "outil non autorisé pour ce rôle"
    try:
        args = _validate_args(spec.parameters, raw_args)
        out = await spec.handler(ctx, args)
        out.data = _bound(out.data, ctx.settings.tool_result_max_chars)
        return "ok", out, out.summary
    except ToolDenied as e:
        return "denied", None, e.message
    except ToolError as e:
        return "error", None, str(e)
    except KeyError as e:                                    # réponse d'API inattendue : on ne devine pas
        return "error", None, f"réponse inattendue de l'API ({e})"
    except Exception as e:  # noqa: BLE001 : un outil ne doit jamais faire tomber la tâche
        return "error", None, f"erreur interne de l'outil ({type(e).__name__})"

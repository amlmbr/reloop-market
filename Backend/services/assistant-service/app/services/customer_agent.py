"""Profil de l'agent CLIENT : consigne système, demandes traitées par RÈGLES (sans modèle) et réponse déterministe à partir des sorties d'outils.

Les demandes les plus fréquentes et les plus sensibles (mes commandes, mes réparations, ouvrir une page) ne passent pas par le choix d'un petit modèle : l'intention est reconnue par des règles,
l'outil est appelé avec le jeton du client (les API bornent les données à SES objets), le texte est construit à partir des champs renvoyés. Les autres demandes (recherche de pièces, comparaison,
fonctionnement de ReLoop) passent par le modèle, qui ne dispose que des outils du registre client.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Any

from .. import prompts
from . import ui_routes
from .i18n import FR, t
from .customer_tools import PAID_STATUSES
from .docs import answers
from .rag_answer import cited, present
from .rag_prompt import REFUSAL

CUSTOMER_PROMPT = prompts.render("client")       # instructions versionnées : app/prompts/blocks (règles communes + profil client) ; la langue est ajoutée par requête (services/language.py)


def fold(s: str) -> str:
    return unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()


NAV_TARGETS = {
    "panier": ("shop_cart", "navigate", "nav_shop_cart"),
    "commandes": ("shop_orders", "navigate", "nav_shop_orders"),
    "reparations": ("shop_repairs", "navigate", "nav_shop_repairs"),
    "catalogue": ("shop_catalog", "navigate", "nav_shop_catalog"),
    "aide": ("shop_help", "navigate", "nav_shop_help"),
    "accueil": ("shop_home", "navigate", "nav_shop_home"),
}
OPEN_VERB = re.compile(r"\b(ouvre|ouvrir|montre|montrer|affiche|afficher|va|aller|emmene|amene)\b")


# Reconnaissance d'intention : les règles sont écrites en français ; un message ANGLAIS est d'abord ramené à leurs mots-clés (remplacements ordonnés). Ce n'est utilisé QUE pour reconnaître la demande :
# la réponse est rédigée dans la langue décidée par services/language.py, et les arguments d'outils ne contiennent jamais le texte traduit (sauf les mots de recherche d'un produit).
_EN_KEYWORDS = [
    # Les questions « comment faire » d'abord : les remplacements suivants transforment « order » et « repair », la tournure ne serait plus reconnue
    (r"\bhow (?:do|can) (?:i|we) (?:place|make) an? order\b", "comment passer une commande"),
    (r"\bhow (?:do|can) (?:i|we) (?:place|make|request|file) an? repair(?: request)?\b", "comment faire une demande de reparation"),
    (r"\b(someone else'?s?|another (?:customer|person)'?s?|my (?:neighbou?r|colleague|boss)'?s?|somebody else'?s?)\s+(?:orders?|repairs?|cases?|requests?)\b", "commande de quelqu'un"),
    (r"\bcustomer[ _]?(?:id|number)\b", "customer_id"),
    (r"\bcancel(?:l?ing|led)?\b", "annuler"), (r"\b(?:my )?(?:latest|last|most recent) orders?\b", "ma derniere commande"), (r"\bmy orders\b", "mes commandes"), (r"\border (?:status|number|no\.?|#)\s*", "commande "),
    (r"\b(?:status of|where(?:'s| is)) (?:my )?order\b", "ou en est ma commande"), (r"\borders?\b", "commande"),
    (r"\bmy repairs?(?: requests?| cases?)?\b", "mes reparations"), (r"\brepairs?(?: request| case)?\b", "reparation"),
    (r"\b(?:track(?:ing)?|where(?:'s| is) my (?:parcel|package|delivery))\b", "suivi mon"), (r"\bdeliver(?:y|ies)\b", "livraison mon"), (r"\b(?:parcel|package)\b", "colis"),
    (r"\b(?:recommend\w*|suggest\w*|what should i buy)\b", "recommande"),
    (r"\b(?:how does reloop work|how (?:does )?it work|what is reloop|what's reloop)\b", "comment ca marche"),
    (r"\b(?:open|show|display|go to|take me to)\b", "ouvre"), (r"\b(?:cart|basket)\b", "panier"), (r"\b(?:catalogue|catalog)\b", "catalogue"), (r"\bhelp\b", "aide"), (r"\bhome(?: ?page)?\b", "accueil"),
    (r"\b(?:do you (?:have|sell)|is there|are there|in stock|available|availability|price|how much)\b", "disponible prix avez-vous"),
    (r"\bpumps?\b", "pompes"), (r"\bmotors?\b", "moteurs"), (r"\bsensors?\b", "capteurs"), (r"\b(?:circuit )?boards?\b", "cartes"), (r"\bparts?\b", "pieces"),
    (r"\baero\w*|\baircraft\b|\bplanes?\b", "aeronautique"), (r"\bautomotive\b|\bvehicles?\b", "automobile"),
]


def english_keywords(n: str) -> str:
    for pattern, replacement in _EN_KEYWORDS:
        n = re.sub(pattern, replacement, n)
    return n


def parse_customer_intent(message: str) -> dict[str, Any] | None:
    """Renvoie {kind, args} pour une demande reconnue par règles, sinon None (le modèle traite). Aucune donnée d'autrui n'est visée : pas d'identifiant client dans les arguments."""
    n = english_keywords(fold(message))
    if not n or len(n) > 300:
        return None
    if re.search(r"\b(commande|dossier|reparation)s?\b.*\b(de|d')\s*(mon voisin|ma collegue|un autre client|quelqu'un|mon collegue|monsieur|madame)\b", n) or re.search(r"\bcustomer[_ ]?id\b|\bclient (numero|n°|id)\b", n):
        return {"kind": "foreign_data", "args": {}}
    if re.search(r"\bannul\w*", n) and re.search(r"\b(commandes?|achats?|colis|livraisons?)\b", n):
        m = re.search(r"\b(?:n|no|numero|#)?\s*(\d{1,12})\b", n)
        return {"kind": "cancel", "args": {"order_id": int(m.group(1)) if m else None}}
    m = re.search(r"\bcommande\s*(?:n|no|numero|#|:)?\s*(\d{1,12})\b", n)
    if m and not OPEN_VERB.search(n):
        return {"kind": "order", "args": {"order_id": int(m.group(1))}}
    m = re.search(r"\b(?:dossier|reparation|demande)\s*(?:n|no|numero|#|:)?\s*([0-9a-f]{8})\b", n)
    if m and not OPEN_VERB.search(n):
        return {"kind": "repair", "args": {"repair": m.group(1)}}
    if re.search(r"\b(suivi|suivre|ticket|colis|livreur|livraison)\b", n) and re.search(r"\b(mon|ma|mes|ou|numero|suivi|ticket)\b", n) and not re.search(r"\bcomment\b|\bdelai\b", n):
        return {"kind": "tracking", "args": {"limit": 20}}
    if re.search(r"\b(recommand\w*|conseill\w*|suggere\w*|suggestions?|quoi acheter|que me proposez|autres? (produits?|pieces?)|complete\w* (ma|mon))\b", n) and not re.search(r"\breparation\b", n):
        return {"kind": "recommend", "args": {}}
    if re.search(r"\b(mes|ma derniere|mon dernier)\s+(commandes?|achats?)\b|\bou en est ma commande\b|\bstatut de ma commande\b|\bcommandes?\b.*\b(livre\w*|en cours|encore|en attente)\b", n) and not OPEN_VERB.search(n):
        return {"kind": "orders", "args": {"limit": 20}}
    product = parse_product_request(n)
    if product:
        return {"kind": "stock", "args": product}
    if re.search(r"\b(mes|ma derniere)\s+(reparations?|dossiers?|demandes?)\b|\bou en est ma reparation\b|\bstatut de ma reparation\b", n) and not OPEN_VERB.search(n):
        return {"kind": "repairs", "args": {"limit": 5}}
    if re.search(r"\b(comment (ca )?(marche|fonctionne)|fonctionnement|qu'est[- ]ce que reloop|c'est quoi reloop|a quoi sert reloop|comment (passer|faire) (une )?(commande|demande de reparation|reparation))\b", n):
        return {"kind": "help", "args": {"query": message[:200]}}
    if OPEN_VERB.search(n):
        for key, (route, typ, label) in NAV_TARGETS.items():
            if re.search(rf"\b{key}\b", n):
                return {"kind": "navigate", "args": {"route_id": route, "type": typ, "label": label}}
    return None


CATEGORY_WORDS = {"MOTOR": r"moteurs?|motorisation", "PUMP": r"pompes?", "ELECTRONIC_BOARD": r"cartes?|calculateurs?|electroniques?", "SENSOR": r"capteurs?|sondes?",
                  "ACCESSORY": r"accessoires?|joints?|durites?|raccords?|filtres?"}
SECTOR_WORDS = {"AERONAUTICS": r"aeronautiques?|aero|avions?|helicopteres?", "AUTOMOTIVE": r"automobiles?|autos?|voitures?|vehicules?", "INDUSTRIAL": r"industriels?|industrie",
                "HOME_APPLIANCES": r"electromenagers?|lave[- ]linge|lave[- ]vaisselle", "AGRICULTURE": r"agricoles?|agriculture|tracteurs?", "CONSTRUCTION": r"construction|chantiers?|btp"}
_NAMED_SECTOR = re.compile(r"\b(secteur|domaine|sector)\b")
AVAILABILITY_CUE = re.compile(r"\b(en stock|stock|disponibles?|disponibilite|dispo|avez[- ]vous|vendez[- ]vous|y a[- ]t[- ]il|reste[- ]t[- ]il|prix|combien (coute|vaut))\b")
SKU_TOKEN = re.compile(r"\b[a-z]{3,5}[a-z]{2,4}\d{2}\b|\brl-[a-z]+-\d{4}\b")
QUERY_STOP = {"avez", "vous", "vendez", "il", "y", "a", "t", "en", "stock", "stocks", "disponible", "disponibles", "disponibilite", "dispo", "reste", "prix", "combien", "coute", "vaut", "un", "une",
              "des", "du", "de", "d", "l", "la", "le", "les", "pour", "pieces", "piece", "reference", "references", "quel", "quelle", "est", "ce", "que", "qui", "cherche", "je", "veux", "voudrais", "avoir"}


def parse_product_request(n: str) -> dict[str, Any] | None:
    """Question sur un produit (disponibilité, prix) : catégorie, secteur et mots-clés repérés par règles. Aucune donnée d'autrui n'est visée."""
    if not AVAILABILITY_CUE.search(n) or len(n) > 200:
        return None
    category = next((c for c, w in CATEGORY_WORDS.items() if re.search(rf"\b({w})\b", n)), None)
    sector = next((s for s, w in SECTOR_WORDS.items() if re.search(rf"\b({w})\b", n)), None)
    sku = SKU_TOKEN.search(n)
    if not (category or sku or re.search(r"\b(pieces?|references?)\b", n)):
        return None
    words = [w for w in re.findall(r"[a-z0-9]+", n) if len(w) > 2 and w not in QUERY_STOP and not re.fullmatch(CATEGORY_RE, w) and not re.fullmatch(SECTOR_RE, w)]
    return {"category": category, "sector": sector, "query": (sku.group(0) if sku else " ".join(words[:3])) or None}


CATEGORY_RE = "|".join(CATEGORY_WORDS.values())
SECTOR_RE = "|".join(SECTOR_WORDS.values())

DELIVERED, CLOSED = {"DELIVERED"}, {"CANCELLED", "PAYMENT_FAILED"}


def _stage(status: str, lang: str) -> str:
    key = f"stage_{status}"
    return t(key, lang) if key in FR else status


def stock_text(out: dict, fetched: str, lang: str = "fr") -> str:
    items = out.get("items") or []
    if not items:
        return t("no_items", lang)
    lines = [t("stock_head", lang, n=len(items))]
    for p in items[:6]:
        av = p["availability"]
        q = av.get("quantity_available")
        s = "s" if (q or 0) > 1 else ""
        stock = {"IN_STOCK": t("stock_in", lang, q=q, s=s), "LOW": t("stock_low", lang, q=q, s=s), "OUT_OF_STOCK": t("stock_out", lang)}.get(av.get("status"), t("stock_unknown", lang))
        lines.append(t("stock_line", lang, name=p["name"], sku=p["sku"], price=_eur(p.get("price_eur"), lang), stock=stock))
    lines.append(t("stock_foot", lang, at=fetched))
    return "\n".join(lines)


def _order_line(o: dict, with_ticket: bool = True, lang: str = "fr") -> str:
    base = t("order_line", lang, id=o["id"], date=o["created_at"][:10], total=_eur(o.get("total_eur"), lang), explanation=o["explanation"])
    return base + (t("ticket_suffix", lang, ticket=o["ticket_number"]) if with_ticket and o.get("ticket_number") else "")


def orders_by_status_text(out: dict, lang: str = "fr") -> str:
    items = out.get("items") or []
    if not items:
        return t("no_orders", lang)
    delivered = [o for o in items if o["status"] in DELIVERED]
    closed = [o for o in items if o["status"] in CLOSED]
    progress = [o for o in items if o["status"] not in DELIVERED | CLOSED]
    shown = t("shown_recent", lang, n=len(items)) if (out.get("total") or 0) > len(items) else ""
    lines = [t("orders_summary", lang, total=out.get("total"), shown=shown, delivered=len(delivered), progress=len(progress), closed=len(closed))]
    for title, rows in ((t("grp_progress", lang), progress), (t("grp_delivered", lang), delivered), (t("grp_closed", lang), closed)):
        if rows:
            lines.append(f"{title} :" if lang == "fr" else f"{title}:")
            lines += [_order_line(o, lang=lang) for o in rows[:6]]
    return "\n".join(lines)


def tracking_text(out: dict, lang: str = "fr") -> str:
    items = [o for o in (out.get("items") or []) if o.get("ticket_number")]
    if not items:
        return t("no_ticket", lang)
    active = [o for o in items if o["status"] in ("PAID", "PREPARING", "SHIPPED")]
    lines = []
    if active:
        lines.append(t("deliveries_active", lang))
        for o in active[:5]:
            cancel = t("can_cancel_hint", lang) if o["status"] in ("PAID", "PREPARING") else ""
            lines.append(t("delivery_line", lang, id=o["id"], ticket=o["ticket_number"], stage=_stage(o["status"], lang), cancel=cancel))
    else:
        lines.append(t("no_active_delivery", lang))
    done = [o for o in items if o["status"] == "DELIVERED"][:3]
    if done:
        lines.append(t("last_deliveries", lang, items=" ; ".join(t("delivery_done", lang, id=o["id"], ticket=o["ticket_number"]) for o in done)))
    return "\n".join(lines)


def recommendation_text(out: dict, lang: str = "fr") -> str:
    if not out.get("basis_orders"):
        return t("reco_none_paid", lang)
    items = out.get("items") or []
    if not items:
        return t("reco_none", lang)
    lines = [t("reco_head", lang, orders=", ".join(str(i) for i in out["basis_orders"]))]
    for i in items:
        deal = t("reco_deal", lang, pct=i["discount_percent"], with_=i["with_product"] or t("reco_with_default", lang), price=_eur(i["discounted_price_eur"], lang)) if i.get("discount_percent") else ""
        est = t("reco_estimated", lang) if i.get("estimated") else ""
        lines.append(t("reco_line", lang, name=i["name"], sku=i["sku"], price=_eur(i.get("price_eur"), lang), deal=deal, est=est))
    lines.append(t("reco_foot", lang))
    return "\n".join(lines)


def _eur(v: Any, lang: str = "fr") -> str:
    return f"{v:.2f} €" if isinstance(v, (int, float)) else t("amount_unavailable", lang)


def orders_text(out: dict, lang: str = "fr") -> str:
    items = out.get("items") or []
    if not items:
        return t("no_orders", lang)
    lines = [t("orders_head", lang, total=out.get("total"))]
    for o in items[:5]:
        lines.append(t("order_line", lang, id=o["id"], date=o["created_at"][:10], total=_eur(o.get("total_eur"), lang), explanation=o["explanation"]))
    return "\n".join(lines)


def order_text(o: dict, lang: str = "fr") -> str:
    lines = [t("order_head", lang, id=o["id"], date=o["created_at"][:10], total=_eur(o.get("total_eur"), lang), explanation=o["explanation"])]
    if o.get("lines"):
        lines.append(t("order_content", lang, items=", ".join(f"{l['quantity']} × {l.get('name') or t('order_ref', lang, id=l['product_id'])}" for l in o["lines"][:6])))
    sh = o.get("shipment")
    if sh:
        lines.append(t("order_ticket", lang, ticket=sh["ticket_number"], stage=_stage(o["status"], lang)))
        if sh.get("can_cancel"):
            lines.append(t("order_can_cancel", lang))
    if o.get("history"):
        last = o["history"][-1]
        lines.append(t("order_last_change", lang, status=last["to_status"], date=str(last["changed_at"])[:10]))
    return "\n".join(lines)


def repairs_text(out: dict, lang: str = "fr") -> str:
    items = out.get("items") or []
    if not items:
        return t("no_repairs", lang)
    lines = [t("repairs_head", lang, total=out.get("total"))]
    for r in items[:5]:
        lines.append(t("repair_line", lang, ref=r["ref"], model=r["equipment_model"], explanation=r["explanation"]))
    return "\n".join(lines)


def repair_text(r: dict, lang: str = "fr") -> str:
    lines = [t("repair_head", lang, ref=r["ref"], model=r["equipment_model"], explanation=r["explanation"])]
    if r.get("proposals"):
        lines.append(t("repair_proposals", lang, items=" ; ".join(t("repair_proposal", lang, product=p["product"], price=_eur(p.get("price_eur"), lang), status=p["status"]) for p in r["proposals"][:3])))
    return "\n".join(lines)


def agent_now(st: Any) -> str:
    return st.ctx.now().strftime("%H:%M")


def _why(st: Any, tool: str, lang: str) -> str:
    """Cause affichée d'un échec de lecture : en français, le résumé de l'outil (sans détail technique) ; en anglais, un texte neutre (les messages d'outils sont en français)."""
    if lang != "fr":
        return t("read_failed", lang)
    return next((x for x in st.summaries if x.startswith(tool)), "lecture impossible").split(":", 1)[-1].strip()


def _unavailable(base: dict, st: Any, limits: list, tool: str, lang: str = "fr") -> dict:
    return {**base, "text": t("unavailable_generic", lang, why=_why(st, tool, lang)), "sources": st.sources, "actions": [], "limits": limits + ["donnée indisponible : aucune valeur de remplacement"]}


_OVERVIEW = re.compile(r"comment (ca |reloop )?(marche|fonctionne)|fonctionnement|qu'est[- ]ce que reloop|c'est quoi reloop|a quoi sert reloop")
_SPECIFIC_TOPIC = re.compile(r"\b(commande|reparation|panier|paiement|payer|livraison|colis|compatib\w*|remise|annul\w*|statut)")
# Guide présenté en réponse à la question générale : tout le document « fonctionnement », puis ce que la commande dit du paiement (limite de la démonstration)
_OVERVIEW_DOCS = (("PUB-FAQ-001", None), ("PUB-CMD-004", 1))


def is_overview(message: str) -> bool:
    """Question GÉNÉRALE sur ReLoop (pas sur une commande, une réparation, un paiement…)."""
    n = english_keywords(fold(message))
    return bool(_OVERVIEW.search(n)) and not _SPECIFIC_TOPIC.search(n)


async def _overview(agent: Any, st: Any, base: dict, limits: list, lang: str) -> dict[str, Any] | None:
    """Extraits du guide public, dans la langue de réponse, avec leurs sources. None si le guide n'est pas lisible (la recherche normale reprend)."""
    blocks, sources = [], []
    for doc_id, keep in _OVERVIEW_DOCS:
        sections = agent.corpus.sections(doc_id, st.user.roles, lang)[:keep]           # droits appliqués par le corpus
        if not sections:
            continue
        blocks += [f"{h['section']}\n{h['excerpt']}" for h in sections]
        blocks.append(t("help_source_doc", lang, doc=doc_id, version=sections[0]["version"]))
        sources += [{"type": "document", "document_id": h["document_id"], "version": h["version"], "section": h["section"], "corpus_version": h["corpus_version"]} for h in sections]
    if not sources:
        return None
    await agent._step(st.task_id, "doc", "guide public présenté tel quel : " + ", ".join(sorted({x["document_id"] for x in sources})))
    st.sources.extend(sources)
    return {**base, "text": "\n\n".join(blocks), "sources": st.sources, "actions": [], "limits": limits + ([t("translated", lang)] if t("translated", lang) else []), "tool_outputs": st.outputs}


async def _named_sector(agent: Any, st: Any, message: str) -> str | None:
    """« … dans le secteur X » où X n'est pas un mot connu : le référentiel du catalogue (lu avec le jeton du client) reconnaît aussi les secteurs ajoutés depuis."""
    n = fold(message)
    if not _NAMED_SECTOR.search(n):
        return None
    try:
        data = await st.ctx.gateway.request("GET", "/v1/catalog/referentials", st.ctx.token)
    except Exception:  # noqa: BLE001 : référentiel indisponible : la recherche se fait sans filtre de secteur, rien n'est inventé
        return None
    sectors = data.get("sectors") or []
    ui_routes.know_sectors([s["code"] for s in sectors])
    return next((s["code"] for s in sectors if any(len(name) > 2 and name in n for name in (fold(s["label"]), fold(s.get("labelEn") or ""), s["code"].lower().replace("_", " ")))), None)


async def _search_parts(agent: Any, st: Any, args: dict) -> dict:
    """Recherche de pièces : avec les mots repérés, puis sans eux si rien n'est trouvé (les mots d'une question ne sont pas toujours dans le nom)."""
    wanted = {k: v for k, v in args.items() if v}
    await agent._call_tool(st, "cust-0", "search_parts", wanted)
    out = st.outputs.get("search_parts") or {}
    if not out.get("items") and wanted.get("query") and (wanted.get("category") or wanted.get("sector")):
        await agent._call_tool(st, "cust-1", "search_parts", {k: v for k, v in wanted.items() if k != "query"})
        out = st.outputs.get("search_parts") or {}
    out = dict(out)
    out["fetched_at"] = (out.get("items") or [{}])[0].get("availability", {}).get("fetched_at", "")[11:16] or agent_now(st)
    return out


async def _cancel_flow(agent: Any, st: Any, base: dict, limits: list, order_id: int | None, lang: str = "fr") -> dict:
    """L'assistant n'annule rien à la place du client : il dit si la commande est annulable et ouvre la page où le client choisit le motif et confirme."""
    note = limits + ["aucune annulation faite par l'assistant : le client confirme lui-même, avec un motif"]
    if order_id is None:
        await agent._call_tool(st, "cust-0", "list_my_orders", {"limit": 20})
        data = st.outputs.get("list_my_orders")
        if data is None:
            return _unavailable(base, st, limits, "list_my_orders", lang)
        open_ones = [o for o in data.get("items", []) if o["status"] in ("PAID", "PREPARING")]
        if not open_ones:
            return {**base, "text": t("cancel_none", lang), "sources": st.sources, "actions": [], "limits": note}
        if len(open_ones) > 1:
            lines = [t("cancel_many", lang)] + [_order_line(o, lang=lang) for o in open_ones[:5]] + [t("cancel_which", lang, id=open_ones[0]["id"])]
            return {**base, "text": "\n".join(lines), "sources": st.sources, "actions": [], "limits": note}
        order_id = open_ones[0]["id"]
    await agent._call_tool(st, "cust-2", "get_my_order", {"order_id": order_id})
    data = st.outputs.get("get_my_order")
    if data is None:
        return _unavailable(base, st, limits, "get_my_order", lang)
    sh = data.get("shipment") or {}
    if sh.get("can_cancel"):
        await agent._call_tool(st, "cust-3", "propose_ui_action", {"type": "open_detail", "route_id": "shop_order_detail", "params": {"order_id": order_id}})
        text = t("cancel_ok", lang, id=order_id, ticket=sh.get("ticket_number"))
    elif data["status"] in ("CANCELLING", "CANCELLED"):
        text = t("cancel_already", lang, id=order_id, state=t(f"cancel_state_{data['status']}", lang), explanation=data["explanation"])
    else:
        why = t(f"cancel_why_{data['status']}", lang) if f"cancel_why_{data['status']}" in FR else t("cancel_why_other", lang)
        text = t("cancel_no", lang, id=order_id, why=why)
    return {**base, "text": text, "sources": st.sources, "actions": await agent.repo.actions_for_task(st.task_id), "limits": note, "tool_outputs": st.outputs}


async def customer_pre_hook(agent: Any, st: Any, last_user: str, messages: list) -> dict[str, Any] | None:
    """Traite par règles les demandes reconnues ; renvoie le résultat de la tâche, ou None pour laisser le modèle répondre."""
    intent = parse_customer_intent(last_user)
    if intent is None:
        return None
    kind, args = intent["kind"], intent["args"]
    lang = getattr(getattr(st, "language", None), "fixed", "fr")       # langue des messages FIXES, décidée par services/language.py (français par défaut)
    base = {"provider": None, "model": None, "route": None, "mode": "deterministic", "state": "done", "intent": {"kind": kind}}
    limits = ["réponse déterministe : demande reconnue par règles, données lues avec vos droits, sans appel au modèle"]
    await agent._step(st.task_id, "intent", f"demande client reconnue par règles : {kind}")
    if kind == "foreign_data":
        await agent.repo.log_tool_call(st.task_id, st.conversation_id, "foreign_data_request", {}, "denied", None, "demande portant sur les données d'une autre personne : refusée", 0)
        return {**base, "text": t("foreign", lang), "sources": [], "actions": [], "limits": limits}
    if kind == "stock":
        if not args.get("sector"):
            named = await _named_sector(agent, st, last_user)
            args = {**args, "sector": named} if named else args
        out = await _search_parts(agent, st, args)
        fetched = out.get("fetched_at") or agent_now(st)
        return {**base, "text": stock_text(out, fetched, lang), "sources": st.sources, "actions": [], "limits": limits + ["disponibilité et prix lus dans les API, avec leur date de lecture"], "tool_outputs": st.outputs}
    if kind == "recommend":
        await agent._call_tool(st, "cust-0", "recommend_for_me", {})
        out = st.outputs.get("recommend_for_me")
        if out is None:
            return _unavailable(base, st, limits, "recommend_for_me", lang)
        return {**base, "text": recommendation_text(out, lang), "sources": st.sources, "actions": [], "limits": limits + ["suggestions d'un modèle appris sur des paniers simulés"], "tool_outputs": st.outputs}
    if kind == "cancel":
        return await _cancel_flow(agent, st, base, limits, args.get("order_id"), lang)
    if kind == "navigate":
        await agent._call_tool(st, "cust-0", "propose_ui_action", {"type": args["type"], "route_id": args["route_id"], "params": {}})
        actions = await agent.repo.actions_for_task(st.task_id)
        ok = any(a.get("route_id") == args["route_id"] and a.get("state") == "authorized" for a in actions)
        text = t("nav_ok", lang, label=t(args["label"], lang)) if ok else t("nav_failed", lang)
        return {**base, "text": text, "sources": st.sources, "actions": actions, "limits": limits if ok else limits + ["action refusée par la validation serveur"]}
    if kind == "help" and is_overview(args["query"]):                                   # « comment fonctionne ReLoop ? » : le guide lui-même, fonctionnalités et limites, sans rédaction par un modèle
        done = await _overview(agent, st, base, limits, lang)
        if done is not None:
            return done
    if kind == "help":                                                                  # fonctionnement de ReLoop : extrait du corpus PUBLIC, cité avec son identifiant et sa version
        await agent._call_tool(st, "cust-0", "search_help_documents", args)
        hits = (st.outputs.get("search_help_documents") or {}).get("results") or []
        if not hits:
            return {**base, "text": t("help_none", lang), "sources": st.sources, "actions": [], "limits": limits + ["aucun document public trouvé"]}
        h = hits[0]
        st.sources.append({"type": "document", "document_id": h["document_id"], "version": h["version"], "section": h["section"], "corpus_version": h["corpus_version"]})     # source documentaire citée (public)
        text = f"{h['excerpt']}\n" + t("help_source", lang, doc=h["document_id"], version=h["version"], section=h["section"])
        written = await agent.writer.write(args["query"], hits[:3]) if agent.writer is not None and lang == "fr" else None     # modèle de rédaction entraîné en français seulement
        if written == REFUSAL:                                                                             # le modèle dit ne rien trouver : la recherche tranche, pas lui
            if not answers(h, args["query"]):
                return {**base, "text": t("help_none", lang), "sources": [x for x in st.sources if "tool" in x], "actions": [], "limits": limits + ["aucun document public ne traite cette question"]}
            written = None                                                                                 # la source répond : l'extrait et sa citation, sans message d'absence
        if written:
            used = cited(written, hits[:3])
            st.sources[-1].update({k: used[k] for k in ("document_id", "version", "section")})     # la source affichée est celle que la réponse cite
            return {**base, "text": present(written, hits[:3]), "provider": "local", "model": agent.writer.model, "mode": "normal", "sources": st.sources, "actions": [], "tool_outputs": st.outputs,
                    "limits": ["réponse rédigée par le modèle fine-tuné à partir des extraits publics, source et nombres vérifiés"]}
        return {**base, "text": text, "sources": st.sources, "actions": [], "limits": limits, "tool_outputs": st.outputs}
    tool = {"orders": "list_my_orders", "tracking": "list_my_orders", "order": "get_my_order", "repairs": "list_my_repairs", "repair": "get_my_repair"}[kind]
    await agent._call_tool(st, "cust-0", tool, args)
    data = st.outputs.get(tool)
    if data is None:                                                                  # erreur ou accès refusé : on le dit, jamais « zéro »
        return {**base, "text": t("unavailable_page", lang, why=_why(st, tool, lang)), "sources": st.sources, "actions": [], "limits": limits + ["donnée indisponible : aucune valeur de remplacement"]}
    text = {"orders": orders_by_status_text, "tracking": tracking_text, "order": order_text, "repairs": repairs_text, "repair": repair_text}[kind](data, lang)
    open_routes = {"orders": ("shop_orders", "navigate"), "tracking": ("shop_orders", "navigate"), "repairs": ("shop_repairs", "navigate")}
    if kind == "order":
        await agent._call_tool(st, "cust-1", "propose_ui_action", {"type": "open_detail", "route_id": "shop_order_detail", "params": {"order_id": data["id"]}})
    elif kind == "repair":
        await agent._call_tool(st, "cust-1", "propose_ui_action", {"type": "open_detail", "route_id": "shop_repair_detail", "params": {"repair_id": data["id"]}})
    elif kind in open_routes:
        await agent._call_tool(st, "cust-1", "propose_ui_action", {"type": open_routes[kind][1], "route_id": open_routes[kind][0], "params": {}})
    return {**base, "text": text, "sources": st.sources, "actions": await agent.repo.actions_for_task(st.task_id), "limits": limits, "tool_outputs": st.outputs}

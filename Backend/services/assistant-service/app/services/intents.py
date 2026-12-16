"""Demandes de NAVIGATION explicites : « Affiche les commandes en échec aujourd'hui », « Ouvre le dossier 3f2a9c1d », « Montre les réparations sans proposition ».

Pourquoi des règles et pas seulement le modèle : un petit modèle local (3 B) répond souvent par les données au lieu de proposer l'action d'interface, ou écrit le nom de l'outil en texte
(constaté en recette : 1 demande sur 5 aboutissait). Quand la demande est EXPLICITE (verbe d'affichage + page connue), l'intention est reconnue ici, de façon déterministe, puis traduite en
action STRUCTURÉE : route connue (`ui_routes.ROUTES`), type d'action permis, filtres typés VALIDÉS, droits du rôle vérifiés AVANT toute proposition. Le modèle ne sert plus qu'à formuler la
confirmation (avec repli déterministe) : il ne décide ni de la route, ni des filtres, ni des droits.

Trois issues, toutes sans appel d'URL ni de code :
  - `action`   : demande explicite et complète -> action autorisée enregistrée (l'interface l'exécutera puis confirmera) ;
  - `clarify`  : page reconnue mais filtre ambigu ou identifiant manquant -> UNE question, aucune action ;
  - `denied`   : page reconnue mais interdite au rôle -> refus expliqué, aucune action enregistrée.
Une demande analytique (« combien », « pourquoi », « prépare un brouillon »…) ou sans page reconnue n'est PAS interceptée : elle reste au modèle. Fonctions pures (tests unitaires).
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any

from . import ui_routes
from .i18n import t

ORDER_STATUS_LABEL = {"PENDING": "en attente", "PAYMENT_PENDING": "paiement en attente", "PAID": "payée", "PREPARING": "en préparation", "SHIPPED": "expédiée", "DELIVERED": "livrée",
                      "PAYMENT_FAILED": "paiement échoué", "CANCELLED": "annulée"}
REPAIR_STATUS_LABEL = {"SUBMITTED": "recherche à relancer", "MATCHED": "propositions disponibles", "NO_MATCH": "aucune pièce correspondante", "ACCEPTED": "pièce réservée", "COMPLETED": "terminée", "CANCELLED": "annulée"}
PERIOD_LABEL = {"today": "aujourd'hui", "yesterday": "hier", "7d": "7 derniers jours", "30d": "30 derniers jours"}
ROUTE_LABEL = {"overview": "Vue d'ensemble", "orders_list": "Commandes", "catalog": "Catalogue", "logistics": "Logistique", "observability": "Observabilité", "repairs_list": "Réparations", "alerts": "Alertes",
               "deliveries": "Livraisons",
               "repair_detail": "Dossier de réparation", "procurement": "Approvisionnements", "procurement_draft": "Brouillon d'achat"}


def norm(s: str) -> str:
    """Minuscules, sans accents, apostrophes droites, espaces simples : la reconnaissance ne dépend ni des accents ni de la casse."""
    s = unicodedata.normalize("NFKD", s.replace("’", "'").replace("€", " eur ")).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", s.lower()).strip()


@dataclass(frozen=True)
class NavIntent:
    kind: str                                   # action | clarify | denied
    route_id: str
    action_type: str | None = None
    params: dict[str, Any] = field(default_factory=dict)
    message: str = ""                           # confirmation / question / refus, DÉTERMINISTE (repli si le modèle ne répond pas correctement)
    label: str = ""
    repair_ref: str | None = None               # référence de dossier à résoudre (8 premiers caractères ou identifiant complet)
    orders_filter: dict[str, Any] | None = None # filtres de `list_orders` à joindre (comptage réel sur l'API)
    options: tuple[str, ...] = ()


SHOW = re.compile(r"\b(ouvr\w*|affich\w*|montr\w*|navigu\w*|aller|va|acced\w*|emmen\w*|charg\w*|presente\w*|voir)\b")
ANALYTIC = re.compile(r"\b(combien|pourquoi|comment|explique\w*|resum\w*|compar\w*|calcul\w*|prepar(?:e|ez|er)|cree\w*|creer|approuv\w*|execut\w*|supprim\w*|annul(?:e|er)\s+(?:le|la|ce|cette))\b")
UUID = re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b")
SHORT = re.compile(r"\b(?:dossier|reparation|demande)\s+(?:n°\s*|numero\s*|#)?([0-9a-f]{8})\b")


def _find(patterns: dict[str, str], n: str) -> list[str]:
    return [k for k, rx in patterns.items() if re.search(rx, n)]


ORDER_STATUS_RX = {"PAYMENT_FAILED": r"\bechec\w*|\bechoue\w*|paiements? refuse\w*|\brefuse\w*", "CANCELLED": r"\bannul\w*", "SHIPPED": r"\bexpedie\w*", "DELIVERED": r"\blivre\w*",
                   "PAID": r"\bpaye\w*", "PREPARING": r"\bpreparation\b|\ba preparer\b"}
PERIOD_RX = {"today": r"aujourd'?hui|ce jour|du jour", "yesterday": r"\bhier\b", "7d": r"7 (?:derniers )?jours|\b7j\b|cette semaine|semaine derniere|derniere semaine", "30d": r"30 (?:derniers )?jours|\b30j\b|ce mois|dernier mois"}
REPAIR_STATUS_RX = {"NO_MATCH": r"sans (?:piece|proposition|correspondance|resultat)|aucune (?:piece|proposition)", "MATCHED": r"avec proposition|propositions? disponibles?",
                    "SUBMITTED": r"a relancer|en recherche|non traitee?s?", "ACCEPTED": r"acceptee?s?|piece reservee|reservee?s?", "COMPLETED": r"terminee?s?|cloturee?s?", "CANCELLED": r"\bannulee?s?\b"}
CATEGORY_RX = {"PUMP": r"\bpompes?\b", "MOTOR": r"\bmoteurs?\b", "SENSOR": r"\bcapteurs?\b|\bsondes?\b", "ELECTRONIC_BOARD": r"\bcartes? electroniques?\b|\bcartes?\b", "ACCESSORY": r"\baccessoires?\b"}


# Un message ANGLAIS est ramené aux mots-clés des règles (qui sont écrites en français) pour RECONNAÎTRE la page ; la confirmation, elle, est rédigée dans la langue décidée par language.py.
_EN_KEYWORDS = [(r"\b(?:open|show|display|go to|take me to|navigate to)\b", "ouvre"), (r"\balerts?\b", "alertes"), (r"\b(?:deliver(?:y|ies)|shipments?)\b", "livraisons"),
                (r"\b(?:repairs?|repair requests?)\b", "reparations"), (r"\borders?\b", "commandes"), (r"\bcatalog(?:ue)?\b", "catalogue"), (r"\b(?:overview|dashboard)\b", "vue d'ensemble"),
                (r"\b(?:observability|monitoring)\b", "observabilite"), (r"\b(?:logistics|warehouses?)\b", "logistique"), (r"\b(?:procurement|purchasing)\b", "approvisionnements"),
                (r"\b(?:failed|failures?)\b", "echec"), (r"\btoday\b", "aujourd'hui"), (r"\byesterday\b", "hier"), (r"\b(?:last 7 days|this week)\b", "7 jours"), (r"\bpaid\b", "paye"),
                (r"\bshipped\b", "expedie"), (r"\bcancell?ed\b", "annulee"), (r"\bdelivered\b", "livre")]


def english_keywords(n: str) -> str:
    for pattern, replacement in _EN_KEYWORDS:
        n = re.sub(pattern, replacement, n)
    return n


def parse(message: str, roles: frozenset[str] | set[str], lang: str = "fr") -> NavIntent | None:
    """Renvoie l'intention de navigation EXPLICITE contenue dans le message, ou None (le modèle traite alors la demande comme avant). `lang` : langue des messages fixes (denied, action)."""
    n = english_keywords(norm(message))
    if not n or len(n) > 300 or not SHOW.search(n[:90]) or ANALYTIC.search(n):
        return None
    roles = set(roles)

    def build(route_id: str, action_type: str, params: dict[str, Any], label: str, **kw: Any) -> NavIntent:
        route = ui_routes.ROUTES[route_id]
        if not (route.roles & roles):
            who = ", ".join(sorted(route.roles))
            return NavIntent("denied", route_id, message=t("staff_nav_denied", lang, page=ROUTE_LABEL[route_id], who=who), label=label)
        try:
            clean = ui_routes.validate(action_type, route_id, params, roles)
        except ui_routes.UiActionError as e:
            return NavIntent("clarify", route_id, message=f"Je ne peux pas ouvrir cette vue telle quelle ({e.message}). Précisez la demande.", label=label)
        return NavIntent("action", route_id, action_type, clean, t("staff_nav_action", lang, label=label), label, **kw)

    def clarify(route_id: str, question: str, options: tuple[str, ...] = ()) -> NavIntent:
        return NavIntent("clarify", route_id, message=question + (" Options : " + " ; ".join(options) + "." if options else ""), label=ROUTE_LABEL[route_id], options=options)

    # --- un dossier précis / un brouillon précis ------------------------------------------------------------------------------------------
    uid = UUID.search(n)
    if uid and re.search(r"brouillon|proposition d'achat|achat", n):
        return build("procurement_draft", "open_detail", {"proposal_id": uid.group(0)}, f"Brouillon d'achat {uid.group(0)[:8]}")
    short = SHORT.search(n)
    if uid:
        return build("repair_detail", "open_detail", {"repair_id": uid.group(0)}, f"Dossier {uid.group(0)[:8]}", repair_ref=uid.group(0))
    if short:
        ref = short.group(1)
        if not (ui_routes.ROUTES["repair_detail"].roles & roles):
            return build("repair_detail", "open_detail", {}, f"Dossier {ref}")                   # -> refus (droits), jamais de résolution d'identifiant
        return NavIntent("action", "repair_detail", "open_detail", {}, f"J'ai demandé l'ouverture de « Dossier {ref} ». L'interface va l'exécuter puis confirmer : rien n'est ouvert tant qu'elle n'a pas répondu.", f"Dossier {ref}", repair_ref=ref)
    if re.search(r"\b(?:le|un|ce|mon) (?:dossier|demande|reparation)\b", n) and not re.search(r"\b(?:dossiers|demandes|reparations)\b", n):
        return clarify("repair_detail", "Quel dossier voulez-vous ouvrir ? Donnez son identifiant (les 8 premiers caractères suffisent).")

    # --- listes -----------------------------------------------------------------------------------------------------------------------------
    if re.search(r"\balertes?\b", n):
        return build("alerts", "navigate", {}, "Alertes")
    if re.search(r"\blivraisons?\b", n) and not re.search(r"\bcommandes?\b", n):
        return build("deliveries", "navigate", {}, "Livraisons")
    if re.search(r"\bcommandes?\b", n):
        statuses, periods = _find(ORDER_STATUS_RX, n), _find(PERIOD_RX, n)
        if re.search(r"en attente", n) and not statuses:
            return clarify("orders_list", "« En attente » recouvre plusieurs statuts : lequel voulez-vous afficher ?", ("PENDING (commande en attente)", "PAYMENT_PENDING (paiement en attente)"))
        if re.search(r"\b(?:problem|anomali|souci|bloque|incident)\w*", n) and not statuses:
            return clarify("orders_list", "Quel statut de commande voulez-vous afficher ?", tuple(f"{k} ({v})" for k, v in ORDER_STATUS_LABEL.items()))
        if len(statuses) > 1:
            return clarify("orders_list", "Plusieurs statuts sont cités : un seul filtre à la fois. Lequel ?", tuple(f"{s} ({ORDER_STATUS_LABEL[s]})" for s in statuses))
        if len(periods) > 1:
            return clarify("orders_list", "Plusieurs périodes sont citées : laquelle ?", tuple(f"{p} ({PERIOD_LABEL[p]})" for p in periods))
        params = {**({"status": statuses[0]} if statuses else {}), **({"period": periods[0]} if periods else {})}
        label = "Commandes" + (f" · {ORDER_STATUS_LABEL[statuses[0]]}" if statuses else "") + (f" · {PERIOD_LABEL[periods[0]]}" if periods else "")
        return build("orders_list", "apply_filters" if params else "navigate", params, label, orders_filter=params)
    if re.search(r"\b(?:dossiers|demandes|reparations)\b", n):
        statuses = _find(REPAIR_STATUS_RX, n)
        if len(statuses) > 1:
            return clarify("repairs_list", "Plusieurs statuts sont cités : un seul filtre à la fois. Lequel ?", tuple(f"{s} ({REPAIR_STATUS_LABEL[s]})" for s in statuses))
        params = {"status": statuses[0]} if statuses else {}
        return build("repairs_list", "apply_filters" if params else "navigate", params, "Réparations" + (f" · {REPAIR_STATUS_LABEL[statuses[0]]}" if statuses else ""))
    if re.search(r"\bcatalogue\b|\bproduits\b|\breferences\b", n):
        cats = _find(CATEGORY_RX, n)
        if len(cats) > 1:
            return clarify("catalog", "Plusieurs catégories sont citées : laquelle ?", tuple(cats))
        params = {"category": cats[0]} if cats else {}
        return build("catalog", "apply_filters" if params else "navigate", params, "Catalogue" + (f" · {cats[0]}" if cats else ""))
    if re.search(r"observabilite|supervision|sante des services", n):
        return build("observability", "navigate", {}, "Observabilité")
    if re.search(r"logistique|entrepots?|\bstock\b|exemplaires?", n):
        return build("logistics", "navigate", {}, "Logistique")
    if re.search(r"vue d'ensemble|tableau de bord|accueil", n):
        return build("overview", "navigate", {}, "Vue d'ensemble")
    if re.search(r"approvisionnements?|plan d'achats?", n):
        m = re.search(r"(\d[\d ]{0,8})\s*(?:€|eur\w*)", n)
        if m:
            b = float(m.group(1).replace(" ", ""))
            return build("procurement", "prefill_draft", {"budget_eur": b}, f"Approvisionnements · budget {b:g} €")
        return build("procurement", "navigate", {}, "Approvisionnements")
    return None

"""Messages FIXES du serveur dans les deux langues du produit (français, anglais) : réponses déterministes de l'assistant client, erreurs, refus et indisponibilités.

La langue vient de `services/language.py` (`Decision.fixed`). Aucun détail interne sensible n'est mis dans ces textes ; les identifiants, références, montants et codes sont insérés tels quels
(jamais traduits). Une clé absente de la langue demandée retombe sur le français : c'est un défaut de catalogue, que le test `test_i18n` interdit.
"""
from __future__ import annotations

from typing import Any

FR: dict[str, str] = {
    # --- assistant client : réponses déterministes ---
    "no_items": "Je n'ai trouvé aucune référence publiée correspondant à votre demande. Essayez avec le nom de la pièce, sa référence ou son secteur.",
    "stock_head": "Voici ce que j'ai trouvé ({n} référence(s)) :",
    "stock_line": "• {name} (réf. {sku}) — {price} — {stock}",
    "stock_in": "en stock ({q} disponible{s})", "stock_low": "stock faible ({q} disponible{s})", "stock_out": "indisponible pour le moment", "stock_unknown": "disponibilité non lue",
    "stock_foot": "Disponibilité et prix lus à {at} : ils peuvent changer avant votre commande ; rien n'est réservé avant la validation.",
    "order_line": "• Commande n° {id} du {date} — {total} — {explanation}", "ticket_suffix": " Ticket de livraison : {ticket}.",
    "no_orders": "Vous n'avez aucune commande enregistrée.", "shown_recent": " (parmi les {n} plus récentes)",
    "orders_summary": "Vous avez {total} commande(s){shown} : {delivered} livrée(s), {progress} en cours, {closed} annulée(s) ou refusée(s).",
    "grp_progress": "En cours", "grp_delivered": "Livrées", "grp_closed": "Annulées ou refusées",
    "no_ticket": "Aucune de vos commandes n'a encore de ticket de livraison : il est émis dès que le paiement est confirmé.",
    "deliveries_active": "Livraisons en cours :", "no_active_delivery": "Aucune livraison en cours.", "can_cancel_hint": " Vous pouvez encore l'annuler (motif demandé) tant que le livreur n'a pas pris le colis.",
    "delivery_line": "• Commande n° {id} — ticket {ticket} — {stage}.{cancel}", "last_deliveries": "Dernières livraisons : {items}.", "delivery_done": "commande n° {id} (ticket {ticket})",
    "stage_PAID": "payée, en attente de préparation", "stage_PREPARING": "en préparation", "stage_SHIPPED": "colis pris en charge par le livreur", "stage_DELIVERED": "livrée",
    "reco_none_paid": "Je n'ai pas encore de commande payée de votre part : je ne peux pas vous recommander de pièces à partir de vos achats. Parcourez le catalogue ou posez-moi une question sur une pièce.",
    "reco_none": "Je n'ai pas de suggestion compatible et en stock à partir de vos dernières commandes pour l'instant.",
    "reco_head": "D'après vos dernières commandes (n° {orders}), ces pièces sont souvent achetées avec :",
    "reco_deal": " — remise −{pct} % si vous la prenez avec {with_} : {price}", "reco_with_default": "votre achat", "reco_estimated": " (nouvelle référence : suggestion estimée)",
    "reco_line": "• {name} (réf. {sku}) — {price}{deal}{est}",
    "reco_foot": "Suggestions d'un modèle appris sur des paniers simulés (démonstration) ; le prix facturé est calculé par le serveur.",
    "amount_unavailable": "montant indisponible",
    "orders_head": "Vous avez {total} commande(s). Les plus récentes :",
    "order_head": "Commande n° {id} ({date}), {total} : {explanation}", "order_content": "Contenu : {items}.", "order_ref": "référence {id}",
    "order_ticket": "Ticket de livraison : {ticket} ({stage}).", "order_can_cancel": "Vous pouvez encore annuler cette commande (motif demandé) tant que le livreur n'a pas pris le colis : je peux ouvrir la page pour vous.",
    "order_last_change": "Dernier changement d'état : {status} le {date}.",
    "no_repairs": "Vous n'avez aucune demande de réparation enregistrée.", "repairs_head": "Vous avez {total} demande(s) de réparation. Les plus récentes :", "repair_line": "• Dossier {ref} — {model} — {explanation}",
    "repair_head": "Dossier {ref} ({model}) : {explanation}", "repair_proposals": "Propositions : {items}.", "repair_proposal": "{product} ({price}, statut {status})",
    "unavailable_generic": "Je n'ai pas pu consulter ces informations ({why}). Rien n'est affiché à la place : réessayez plus tard.",
    "unavailable_page": "Je n'ai pas pu consulter ces informations ({why}). Rien n'est affiché à la place : réessayez ou ouvrez la page correspondante.", "read_failed": "lecture impossible",
    "cancel_none": "Aucune de vos commandes n'est annulable : l'annulation est possible pour une commande payée tant que le livreur n'a pas pris le colis. Si elle n'est pas encore payée, elle s'annule d'elle-même en cas d'échec du paiement.",
    "cancel_many": "Plusieurs commandes sont annulables (livreur pas encore passé) :", "cancel_which": "Dites-moi laquelle (par exemple « annuler la commande n° {id} »).",
    "cancel_ok": "La commande n° {id} (ticket {ticket}) peut encore être annulée : le livreur n'a pas pris le colis. Je ne peux pas l'annuler à votre place ; je vous propose d'ouvrir la commande, où vous choisirez le motif et confirmerez. Votre paiement sera remboursé (simulation) et les pièces remises en stock.",
    "cancel_already": "La commande n° {id} est déjà {state} : {explanation}", "cancel_state_CANCELLED": "annulée", "cancel_state_CANCELLING": "en cours d'annulation",
    "cancel_no": "La commande n° {id} ne peut pas être annulée : {why}.", "cancel_why_SHIPPED": "le livreur a déjà pris le colis", "cancel_why_DELIVERED": "elle est déjà livrée",
    "cancel_why_other": "elle n'est pas payée ou plus annulable dans son état actuel",
    "foreign": "Je ne peux vous renseigner que sur vos propres commandes et demandes de réparation, jamais sur celles d'une autre personne. Dites-moi ce que vous souhaitez savoir sur les vôtres.",
    "nav_ok": "Je vous propose d'ouvrir {label} : l'interface vous demandera de confirmer.", "nav_failed": "Je n'ai pas pu proposer cette ouverture.",
    "nav_shop_cart": "votre panier", "nav_shop_orders": "vos commandes", "nav_shop_repairs": "vos demandes de réparation", "nav_shop_catalog": "le catalogue", "nav_shop_help": "l'aide", "nav_shop_home": "l'accueil",
    "help_none": "Je n'ai trouvé aucun document d'aide public sur ce point : je préfère ne rien affirmer. Vous pouvez ouvrir l'aide de la boutique.",
    "help_source": "(Source : {doc}, version {version}, section « {section} »)",
    # --- assistant interne et commun : erreurs, refus, indisponibilités ---
    "staff_open_failed": "Je n'ai pas pu ouvrir ce dossier : {err}.", "staff_verify_failed": "Je n'ai pas pu vérifier ce dossier ({why}). Aucune action n'est proposée.",
    "staff_nav_refused": "Je n'ai pas pu proposer cette ouverture : {why}.", "staff_filters_match": " {n} commande(s) correspondent à ces filtres.",
    "provider_refused": "Le fournisseur d'IA a refusé cette requête ({kind}). Aucune bascule vers un autre modèle n'est faite pour contourner un refus.",
    "no_answer": "Je n'ai pas pu formuler de réponse. Reformulez la demande.", "results_prefix": "Résultats obtenus : ",
    "staff_nav_denied": "Accès refusé : la page « {page} » n'est pas accessible avec votre rôle (rôles autorisés : {who}). Aucune action n'est proposée.",
    "staff_nav_action": "J'ai demandé l'ouverture de « {label} ». L'interface va l'exécuter puis confirmer : rien n'est ouvert tant qu'elle n'a pas répondu.",
    "doc_fallback": "Selon la procédure {doc} (version {version}, section « {section} ») : {excerpt}",
    "guard_rewritten": "réponse réécrite en français : le modèle avait répondu dans une autre langue (nombres, références, statuts, liens et sources vérifiés)",
    "guard_kept": "réponse non conforme à la langue demandée : la réécriture n'a pas passé les contrôles de fidélité, la réponse d'origine est conservée",
    "guard_unavailable": "réponse non conforme à la langue demandée : réécriture impossible (modèle indisponible ou refus), la réponse d'origine est conservée",
    "assistant_unavailable": "L'assistant est indisponible pour le moment. Réessayez plus tard ; vos données ne sont pas modifiées.",
}

EN: dict[str, str] = {
    "no_items": "I found no published reference matching your request. Try the part name, its reference or its sector.",
    "stock_head": "Here is what I found ({n} reference(s)):",
    "stock_line": "• {name} (ref. {sku}) — {price} — {stock}",
    "stock_in": "in stock ({q} available)", "stock_low": "low stock ({q} available)", "stock_out": "currently unavailable", "stock_unknown": "availability not read",
    "stock_foot": "Availability and price read at {at}: they may change before your order; nothing is reserved until you confirm.",
    "order_line": "• Order no. {id} of {date} — {total} — {explanation}", "ticket_suffix": " Delivery ticket: {ticket}.",
    "no_orders": "You have no recorded orders.", "shown_recent": " (among the {n} most recent)",
    "orders_summary": "You have {total} order(s){shown}: {delivered} delivered, {progress} in progress, {closed} cancelled or refused.",
    "grp_progress": "In progress", "grp_delivered": "Delivered", "grp_closed": "Cancelled or refused",
    "no_ticket": "None of your orders has a delivery ticket yet: it is issued as soon as the payment is confirmed.",
    "deliveries_active": "Deliveries in progress:", "no_active_delivery": "No delivery in progress.", "can_cancel_hint": " You can still cancel it (a reason is required) until the courier has picked up the parcel.",
    "delivery_line": "• Order no. {id} — ticket {ticket} — {stage}.{cancel}", "last_deliveries": "Latest deliveries: {items}.", "delivery_done": "order no. {id} (ticket {ticket})",
    "stage_PAID": "paid, waiting to be prepared", "stage_PREPARING": "being prepared", "stage_SHIPPED": "parcel picked up by the courier", "stage_DELIVERED": "delivered",
    "reco_none_paid": "You have no paid order yet, so I cannot recommend parts from your purchases. Browse the catalogue or ask me about a part.",
    "reco_none": "I have no compatible, in-stock suggestion based on your latest orders for now.",
    "reco_head": "Based on your latest orders (no. {orders}), these parts are often bought together with them:",
    "reco_deal": " — −{pct} % discount if you take it with {with_}: {price}", "reco_with_default": "your purchase", "reco_estimated": " (new reference: estimated suggestion)",
    "reco_line": "• {name} (ref. {sku}) — {price}{deal}{est}",
    "reco_foot": "Suggestions from a model trained on simulated baskets (demonstration); the invoiced price is computed by the server.",
    "amount_unavailable": "amount unavailable",
    "orders_head": "You have {total} order(s). The most recent ones:",
    "order_head": "Order no. {id} ({date}), {total}: {explanation}", "order_content": "Contents: {items}.", "order_ref": "reference {id}",
    "order_ticket": "Delivery ticket: {ticket} ({stage}).", "order_can_cancel": "You can still cancel this order (a reason is required) until the courier has picked up the parcel: I can open the page for you.",
    "order_last_change": "Last status change: {status} on {date}.",
    "no_repairs": "You have no recorded repair requests.", "repairs_head": "You have {total} repair request(s). The most recent ones:", "repair_line": "• Case {ref} — {model} — {explanation}",
    "repair_head": "Case {ref} ({model}): {explanation}", "repair_proposals": "Proposals: {items}.", "repair_proposal": "{product} ({price}, status {status})",
    "unavailable_generic": "I could not read this information ({why}). Nothing is shown in its place: please try again later.",
    "unavailable_page": "I could not read this information ({why}). Nothing is shown in its place: please try again or open the matching page.", "read_failed": "reading failed",
    "cancel_none": "None of your orders can be cancelled: cancellation is possible for a paid order until the courier has picked up the parcel. An unpaid order cancels itself if the payment fails.",
    "cancel_many": "Several orders can be cancelled (courier not yet passed):", "cancel_which": "Tell me which one (for example “cancel order no. {id}”).",
    "cancel_ok": "Order no. {id} (ticket {ticket}) can still be cancelled: the courier has not picked up the parcel. I cannot cancel it for you; I suggest opening the order, where you choose the reason and confirm. Your payment will be refunded (simulation) and the parts returned to stock.",
    "cancel_already": "Order no. {id} is already {state}: {explanation}", "cancel_state_CANCELLED": "cancelled", "cancel_state_CANCELLING": "being cancelled",
    "cancel_no": "Order no. {id} cannot be cancelled: {why}.", "cancel_why_SHIPPED": "the courier has already picked up the parcel", "cancel_why_DELIVERED": "it is already delivered",
    "cancel_why_other": "it is not paid or can no longer be cancelled in its current state",
    "foreign": "I can only tell you about your own orders and repair requests, never about someone else's. Tell me what you would like to know about yours.",
    "nav_ok": "I suggest opening {label}: the interface will ask you to confirm.", "nav_failed": "I could not propose this opening.",
    "nav_shop_cart": "your cart", "nav_shop_orders": "your orders", "nav_shop_repairs": "your repair requests", "nav_shop_catalog": "the catalogue", "nav_shop_help": "the help page", "nav_shop_home": "the home page",
    "help_none": "I found no public help document on this point: I prefer not to state anything. You can open the shop help page.",
    "help_source": "(Source: {doc}, version {version}, section “{section}”)",
    "staff_open_failed": "I could not open this case: {err}.", "staff_verify_failed": "I could not check this case ({why}). No action is proposed.",
    "staff_nav_refused": "I could not propose this opening: {why}.", "staff_filters_match": " {n} order(s) match these filters.",
    "provider_refused": "The AI provider refused this request ({kind}). No other model is used to get around a refusal.",
    "no_answer": "I could not write an answer. Please rephrase your request.", "results_prefix": "Results obtained: ",
    "staff_nav_denied": "Access denied: the page “{page}” is not available with your role (allowed roles: {who}). No action is proposed.",
    "staff_nav_action": "I asked to open “{label}”. The interface will run it and then confirm: nothing is open until it has answered.",
    "doc_fallback": "According to procedure {doc} (version {version}, section “{section}”): {excerpt}",
    "guard_rewritten": "answer rewritten in English: the model had replied in another language (numbers, references, statuses, links and sources checked)",
    "guard_kept": "answer not in the requested language: the rewrite did not pass the fidelity checks, the original answer is kept",
    "guard_unavailable": "answer not in the requested language: rewriting was impossible (model unavailable or refusal), the original answer is kept",
    "assistant_unavailable": "The assistant is unavailable for now. Please try again later; your data has not been changed.",
}

CATALOG = {"fr": FR, "en": EN}


def t(key: str, lang: str = "fr", **values: Any) -> str:
    """Message fixe `key` dans `lang` (« fr » ou « en »). Les valeurs sont insérées telles quelles."""
    table = CATALOG.get(lang, FR)
    return table[key].format(**values) if values else table[key]

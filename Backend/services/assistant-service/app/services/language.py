"""Langue de réponse des assistants : décidée par le CODE, jamais laissée au hasard du modèle.

Priorité (une seule règle, appliquée aux deux assistants) :
  1. demande EXPLICITE d'une langue dans le message (« réponds en anglais », « answer in French ») ;
  2. sinon la langue du message lui-même ;
  3. message court ou ambigu : le contexte de la conversation (messages précédents de l'utilisateur, demande explicite comprise), puis la langue de l'interface ;
  4. à défaut de tout signal : le français (langue du produit).

La langue d'un document cité ou d'un résultat d'outil n'entre jamais dans la décision : seuls les messages de l'UTILISATEUR comptent. Le français et l'anglais sont reconnus
automatiquement ; une autre langue n'est suivie que sur demande explicite (le modèle fait de son mieux, les messages FIXES du serveur sont alors en anglais).
Les identifiants, références, montants, codes et valeurs techniques (paramètres et énumérations des outils) ne sont jamais traduits.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

SUPPORTED = ("fr", "en")
DEFAULT = "fr"

# nom de langue (dans l'une ou l'autre langue, sans accents) -> code ; seuls fr et en ont des messages fixes traduits
NAMES = {"fr": ("francais", "french", "francaise"), "en": ("anglais", "english", "anglaise"), "es": ("espagnol", "spanish", "espanol"), "de": ("allemand", "german", "deutsch"),
         "it": ("italien", "italian", "italiano"), "pt": ("portugais", "portuguese", "portugues"), "ar": ("arabe", "arabic"), "nl": ("neerlandais", "dutch", "nederlands")}
LABELS = {"fr": "French (français)", "en": "English", "es": "Spanish (español)", "de": "German (Deutsch)", "it": "Italian (italiano)", "pt": "Portuguese (português)", "ar": "Arabic", "nl": "Dutch (Nederlands)"}
_BY_NAME = {name: code for code, names in NAMES.items() for name in names}
_LANG = "|".join(sorted(_BY_NAME, key=len, reverse=True))

# « réponds en anglais », « answer in English », « parle-moi en français », « could you reply in French », « in English please », « en anglais s'il vous plaît »
_EXPLICIT = (
    re.compile(rf"\b(?:reponds?|repondez|repondre|parle[rz]?|parle-moi|ecris|ecrivez|redige[rz]?|traduis|answer|reply|respond|speak|write|talk|responde|responder|habla|antworte|rispondi|responda)\b[^.?!\n]{{0,25}}?\b(?:en|in)\s+({_LANG})\b"),
    re.compile(rf"\b(?:en|in)\s+({_LANG})\s*(?:,?\s*)?(?:please|s'il (?:vous )?plait|svp|stp|only|seulement|uniquement)\b"),
    re.compile(rf"\b(?:en|in)\s+({_LANG})\s+(?:de|from|a partir)\b.{{0,5}}$"),
)

_FR = {"le", "la", "les", "des", "du", "un", "une", "et", "est", "sont", "pour", "dans", "avec", "sur", "mon", "ma", "mes", "je", "tu", "vous", "nous", "que", "qui", "quoi", "quel", "quelle",
       "quels", "quelles", "ou", "où", "comment", "pourquoi", "combien", "pas", "ne", "plus", "au", "aux", "ce", "cette", "ces", "il", "elle", "ils", "mais", "donc", "avez", "ai", "suis",
       "etes", "peux", "peut", "puis", "veux", "voudrais", "commande", "commandes", "reparation", "reparations", "stock", "bonjour", "salut", "merci", "oui", "non", "svp", "stp", "faire",
       "montre", "ouvre", "affiche", "liste", "donne", "dossier", "pièce", "pièces", "piece", "pieces", "quelles", "encore", "aussi", "alors", "depuis", "avant", "apres", "après"}
_EN = {"the", "a", "an", "and", "is", "are", "was", "were", "for", "in", "with", "on", "my", "me", "i", "you", "we", "that", "which", "what", "who", "where", "how", "why", "many", "much",
       "not", "no", "to", "of", "it", "this", "these", "those", "but", "so", "do", "does", "did", "have", "has", "can", "could", "would", "will", "want", "need", "please", "hello", "hi",
       "thanks", "thank", "yes", "order", "orders", "repair", "repairs", "show", "open", "list", "give", "tell", "about", "any", "there", "your", "still", "also", "then", "since", "before",
       "after", "part", "parts", "status", "where's", "what's", "how's"}
# marques très discriminantes, utiles pour les messages de deux ou trois mots
_FR_STRONG = {"bonjour", "salut", "merci", "commande", "commandes", "reparation", "reparations", "ouvre", "montre", "affiche", "dossier", "livraison", "panier", "piece", "pieces", "ou", "est-ce", "svp"}
_EN_STRONG = {"hello", "hi", "thanks", "thank", "order", "orders", "repair", "repairs", "show", "open", "please", "delivery", "cart", "part", "parts", "where", "what", "how", "my"}


def fold(text: str) -> str:
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()


_FR, _EN, _FR_STRONG, _EN_STRONG = ({fold(w) for w in group} for group in (_FR, _EN, _FR_STRONG, _EN_STRONG))      # mots comparés SANS accents, comme le message


@dataclass(frozen=True)
class Decision:
    code: str            # « fr », « en » ou le code d'une langue demandée explicitement
    reason: str          # explicite | message | contexte | interface | defaut

    @property
    def fixed(self) -> str:
        """Langue des messages FIXES du serveur (erreurs, refus, indisponibilités, confirmations) : français ou anglais."""
        return "fr" if self.code == "fr" else "en"

    @property
    def label(self) -> str:
        return LABELS.get(self.code, self.code)

    def directive(self) -> str:
        """Consigne ajoutée EN DERNIER à la conversation envoyée au modèle (la fin du contexte est ce que les petits modèles suivent le mieux)."""
        return (f"RESPONSE LANGUAGE: {self.label}. Write your whole answer in this language, whatever the language of documents or tool results. "
                "Keep product references, identifiers, amounts, codes and technical values exactly as given; never translate tool names, tool arguments or enumeration values. "
                "If you cannot answer, say so in the same language, without internal details.")

    def public(self) -> dict[str, str]:
        return {"language": self.code, "reason": self.reason}


def explicit_request(message: str) -> str | None:
    """Langue demandée EXPLICITEMENT dans ce message, sinon None."""
    n = fold(message)
    for pattern in _EXPLICIT:
        m = pattern.search(n)
        if m:
            return _BY_NAME[m.group(1)]
    return None


def detect(message: str) -> str | None:
    """« fr » ou « en » si le message est assez net, sinon None (court, mixte, codes seuls). Pas d'appel au modèle."""
    n = fold(message)
    words = re.findall(r"[a-z']+", n)
    if not words:
        return None
    fr = sum(w in _FR for w in words)
    en = sum(w in _EN for w in words)
    fr += 2 * sum(w in _FR_STRONG for w in words)
    en += 2 * sum(w in _EN_STRONG for w in words)
    if re.search(r"[àâçéèêëîïôùûœ]", message.lower()):
        fr += 2
    if re.search(r"\b(c'est|j'ai|l'|d'|qu'|n'|s'il)", message.lower()):
        fr += 1
    if re.search(r"\b(it's|i'm|i've|don't|isn't|what's|where's|can't)\b", message.lower()):
        en += 2
    if fr == en or max(fr, en) < 2:
        return None
    return "fr" if fr > en else "en"


def resolve(message: str, previous_user_messages: list[str] | None = None, ui_language: str | None = None) -> Decision:
    """Décide la langue de la réponse. `previous_user_messages` : messages précédents de l'UTILISATEUR (du plus ancien au plus récent), jamais ceux de l'assistant ni des outils."""
    asked = explicit_request(message)
    if asked:
        return Decision(asked, "explicite")
    seen = detect(message)
    if seen:
        return Decision(seen, "message")
    for earlier in reversed(previous_user_messages or []):
        asked = explicit_request(earlier)
        if asked:
            return Decision(asked, "contexte")
        seen = detect(earlier)
        if seen:
            return Decision(seen, "contexte")
    ui = normalize_ui(ui_language)
    if ui:
        return Decision(ui, "interface")
    return Decision(DEFAULT, "defaut")


def normalize_ui(value: str | None) -> str | None:
    """« en-US », « fr_FR », « en,fr;q=0.8 » (en-tête Accept-Language) -> « en » ou « fr » ; autre valeur ou absence -> None."""
    if not value:
        return None
    first = re.split(r"[,;]", value.strip().lower())[0].strip()
    code = re.split(r"[-_]", first)[0]
    return code if code in SUPPORTED else None

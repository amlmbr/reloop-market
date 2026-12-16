"""Contrôles de FIDÉLITÉ d'une réécriture de réponse dans une autre langue (français <-> anglais). Fonctions pures, sans modèle.

Une réécriture n'est retenue que si elle conserve, à l'identique : les nombres (montants, quantités, versions), les identifiants et références (UUID, codes comme LIV-…, RL-…, PROC-…), les statuts
(PAID, PAYMENT_FAILED…), les liens et chemins, les identifiants de sources citées ; et, de façon équivalente entre les deux langues : la présence des négations et des conditions (si / sauf /
tant que / seulement). Ces contrôles sont des COMPARAISONS DE FORME : ils ne prouvent pas le sens d'une phrase. Ils sont volontairement sévères : au moindre doute, la réponse d'origine est
conservée (le fait juste vaut mieux que la bonne langue).
"""
from __future__ import annotations

import re
from collections import Counter

_NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
_UUID = re.compile(r"\b[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}\b")
_CODE = re.compile(r"\b(?:[A-Z]{2,}[A-Z0-9]*(?:[-_][A-Z0-9]+)+|[0-9a-f]{8}(?![0-9a-zA-Z-]))\b")
_STATUS = re.compile(r"\b[A-Z]{3,}(?:_[A-Z]+)*\b")
_LINK = re.compile(r"https?://[^\s)\]]+|(?<![\w.])/[a-zA-Z][\w\-./]*(?:\?[^\s)\]]*)?")
_SOURCE = re.compile(r"(?i)\bsources?\s*:\s*([^,)\n]+)")

# (marqueurs français, marqueurs anglais) : la réécriture doit en porter si et seulement si l'original en porte
_MEANING = {
    "négation": (r"\b(?:pas|jamais|aucune?|rien|non|sans)\b|\bne plus\b|\bn[e']\s?\w+\s+(?:plus|que)\b|\bimpossible\b|\bindisponible\w*", r"\b(?:not|no|never|none|nothing|without|cannot|unavailable|impossible|unable)\b|n't\b"),
    "condition « si / quand »": (r"\bsi\b|\bs'il\w*|\blorsque?\b|\bquand\b|\ben cas\b", r"\bif\b|\bwhen\b|\bwhether\b|\bin case\b|\bonce\b"),
    "condition « sauf / à moins »": (r"\bsauf\b|\ba moins\b|à moins|\bhormis\b|\bexcepte\b", r"\bunless\b|\bexcept\b"),
    "condition « tant que / jusqu'à »": (r"\btant que\b|jusqu['’]|\bavant que\b", r"\buntil\b|\bas long as\b|\bbefore\b"),
    "restriction « seulement »": (r"\bseulement\b|\buniquement\b|\bseule?s?\b", r"\bonly\b|\bsolely\b|\balone\b"),
}


def _items(pattern: re.Pattern, text: str) -> Counter:
    return Counter(m.group(1).strip().casefold() if pattern is _SOURCE else m.group(0).rstrip(".,;:") for m in pattern.finditer(text))


def check_rewrite(original: str, rewritten: str, source_lang: str, target_lang: str) -> list[str]:
    """Motifs de rejet (vide = fidèle au sens des contrôles). Les motifs nomment une CATÉGORIE, jamais le contenu."""
    reasons: list[str] = []
    for label, pattern in (("nombres", _NUMBER), ("identifiants UUID", _UUID), ("références et codes", _CODE), ("statuts", _STATUS), ("liens", _LINK), ("sources citées", _SOURCE)):
        if _items(pattern, original) != _items(pattern, rewritten):
            reasons.append(f"{label} modifiés")
    index = {"fr": 0, "en": 1}
    for label, markers in _MEANING.items():
        before = bool(re.search(markers[index[source_lang]], original, re.I))
        after = bool(re.search(markers[index[target_lang]], rewritten, re.I))
        if before != after:
            reasons.append(f"{label} {'perdue' if before else 'ajoutée'}")
    return reasons

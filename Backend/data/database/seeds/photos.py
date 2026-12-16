"""Rattachement des photographies réelles aux références du jeu de démonstration (catalogue MongoDB).

Les références du jeu de démonstration sont SYNTHÉTIQUES : aucune photographie de « la » pièce vendue n'existe. Chaque photo rattachée est donc une photo
ILLUSTRATIVE D'UNE FAMILLE de pièces (`representation = "family"`), libellée comme telle à l'écran ; elle ne prouve ni compatibilité, ni état, ni modèle.
Quand aucune photo de famille pertinente et autorisée n'est disponible, la référence n'a AUCUNE image : l'interface affiche « Photo indisponible ».
Aucune photo d'une autre famille n'est attribuée pour masquer l'absence. Sources, auteurs et licences : docs/assets/photo-manifest.csv (lu ici), crédits : docs/assets/README.md.
"""
from __future__ import annotations

import csv
from functools import lru_cache
from pathlib import Path

MANIFEST = Path(__file__).resolve().parents[4] / "docs" / "assets" / "photo-manifest.csv"

# (secteur, catégorie, mot du libellé en minuscules ou "*") -> asset_id ; première règle qui correspond.
# Retirées le 2026-12-16 (mauvais type de pièce) : la sonde lambda (RL-PH-02) pour les capteurs de vitesse de roue et de pression des pneus ; les joints à lentille métalliques
# haute pression (RL-PH-09) pour un joint de groupe en caoutchouc et un joint hydraulique d'avion. Ces images restent dans la bibliothèque, sans association.
RULES: list[tuple[str, str, str, str]] = [
    ("aeronautics", "accessory", "connecteur", "RL-PH-05"),
    ("aeronautics", "electronic_board", "calculateur", "RL-PH-07"),
    ("aeronautics", "motor", "*", "RL-PH-04"),
    ("aeronautics", "sensor", "pression", "RL-PH-01"),
    ("automotive", "accessory", "connecteur", "RL-PH-05"),
    ("automotive", "electronic_board", "calculateur", "RL-PH-06"),
    ("automotive", "motor", "*", "RL-PH-03"),
    ("industrial", "motor", "motoréducteur", "RL-PH-03"),
    ("industrial", "motor", "*", "RL-PH-04"),
    ("industrial", "pump", "circulation", "RL-PH-08"),
    ("industrial", "pump", "rotative", "RL-PH-08"),
]
FAMILY_LABEL = {"RL-PH-01": "capteurs de pression aéronautiques (ici un tube de Pitot)", "RL-PH-02": "capteurs automobiles (ici une sonde lambda)", "RL-PH-03": "motoréducteurs",
                "RL-PH-04": "moteurs électriques", "RL-PH-05": "connecteurs multibroches", "RL-PH-06": "calculateurs automobiles", "RL-PH-07": "calculateurs embarqués",
                "RL-PH-08": "pompes centrifuges", "RL-PH-09": "joints haute pression"}


@lru_cache(maxsize=1)
def manifest() -> dict[str, dict]:
    with MANIFEST.open(encoding="utf-8", newline="") as f:
        return {r["asset_id"]: r for r in csv.DictReader(f)}


def images_for(sector: str, category: str, label: str) -> list[dict]:
    """Images à enregistrer pour une référence (liste vide = « Photo indisponible »)."""
    low = label.lower()
    for sec, cat, word, asset in RULES:
        if sec == sector and cat == category and (word == "*" or word in low):
            m = manifest()[asset]
            lic = m["license_or_permission"].split(" (")[0]
            return [{"path": f"/photos/{asset}", "alt": m["alt_text"], "source": m["source_url"], "license": lic, "credit": m["required_credit"], "asset_id": asset,
                     "representation": "family", "is_placeholder": False, "width": int(m["width"]), "height": int(m["height"])}]
    return []


# Classement des images qu'aucune règle n'associe à un produit (elles restent réutilisables). La photo éditoriale de l'accueil n'est pas une image de produit.
UNASSIGNED = {"RL-PH-02": (["automotive"], ["sensor"]), "RL-PH-09": (["industrial"], ["accessory"])}
NOT_FOR_PRODUCTS = {"RL-PH-10"}


def library_documents() -> list[dict]:
    """Les images du manifeste, prêtes pour la bibliothèque : secteurs et catégories déduits des règles d'association."""
    out = []
    for asset, m in manifest().items():
        if asset in NOT_FOR_PRODUCTS:
            continue
        sectors = {sec for sec, _, _, a in RULES if a == asset} | set(UNASSIGNED.get(asset, ([], []))[0])
        categories = {cat for _, cat, _, a in RULES if a == asset} | set(UNASSIGNED.get(asset, ([], []))[1])
        out.append({"_id": asset, "path": f"/photos/{asset}", "title": (FAMILY_LABEL.get(asset) or m["alt_text"].split(" (")[0])[:120].capitalize(), "description": "",
                    "alt": m["alt_text"][:300], "representation": "family", "license": m["license_or_permission"].split(" (")[0], "credit": m["required_credit"][:200],
                    "source": m["source_url"], "author": m["creator"][:120], "sectors": sorted(sectors), "categories": sorted(categories), "manufacturer": "", "model": "",
                    "rights_declared": True, "origin": "seed", "width": int(m["width"]), "height": int(m["height"])})
    return out

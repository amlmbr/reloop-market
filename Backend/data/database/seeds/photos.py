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

# (secteur, catégorie, mot du libellé en minuscules ou "*") -> asset_id ; première règle qui correspond. Le TYPE de pièce montré doit être celui de la référence : une proximité de
# thème ne suffit pas. Sans photo réutilisable du bon type, aucune règle : « Photo indisponible ».
# Sans photo au 2026-12-17 : joint de groupe (profil propre aux machines à café), filtre de rechange (le libellé ne dit pas quoi filtrer), kit de détartrage, support de
# portafiltre, sonde NTC (les images trouvées montrent une thermistance de limitation de courant), pompe de direction assistée, servomoteur de gouverne et moteur de volet.
# Retirées le 2026-12-16/17 : sonde lambda (RL-PH-02) pour les capteurs de roue et de pneus ; joints à lentille (RL-PH-09) pour des joints d'étanchéité ; tube de Pitot (RL-PH-01)
# pour un capteur de pression cabine ; grand moteur en coupe (RL-PH-04) pour de petits moteurs ; ancienne grande pompe (RL-PH-08) pour de petites pompes. Elles restent dans la bibliothèque.
RULES: list[tuple[str, str, str, str]] = [
    ("aeronautics", "accessory", "connecteur", "RL-PH-05"),
    ("aeronautics", "accessory", "joint", "RL-PH-15"),
    ("aeronautics", "electronic_board", "calculateur", "RL-PH-07"),
    ("aeronautics", "pump", "hydraulique", "RL-PH-31"),
    ("aeronautics", "pump", "carburant", "RL-PH-32"),
    ("aeronautics", "sensor", "pression", "RL-PH-20"),
    ("aeronautics", "sensor", "température", "RL-PH-21"),
    ("automotive", "accessory", "connecteur", "RL-PH-05"),
    ("automotive", "accessory", "durite", "RL-PH-34"),
    ("automotive", "electronic_board", "calculateur", "RL-PH-06"),
    ("automotive", "motor", "*", "RL-PH-03"),
    ("automotive", "pump", "huile", "RL-PH-14"),
    ("automotive", "sensor", "vitesse de roue", "RL-PH-11"),
    ("automotive", "sensor", "pneus", "RL-PH-12"),
    ("industrial", "accessory", "raccord", "RL-PH-33"),
    ("industrial", "electronic_board", "commande", "RL-PH-22"),
    ("industrial", "electronic_board", "puissance", "RL-PH-23"),
    ("industrial", "electronic_board", "alimentation", "RL-PH-24"),
    ("industrial", "electronic_board", "affichage", "RL-PH-25"),
    ("industrial", "motor", "motoréducteur", "RL-PH-03"),
    ("industrial", "motor", "broyeur", "RL-PH-29"),
    ("industrial", "motor", "*", "RL-PH-30"),
    ("industrial", "pump", "vibratoire", "RL-PH-13"),
    ("industrial", "pump", "doseuse", "RL-PH-27"),
    ("industrial", "pump", "rotative", "RL-PH-26"),
    ("industrial", "pump", "circulation", "RL-PH-28"),
    ("industrial", "sensor", "température", "RL-PH-19"),
    ("industrial", "sensor", "pression", "RL-PH-20"),
    ("industrial", "sensor", "niveau", "RL-PH-17"),
    ("industrial", "sensor", "débit", "RL-PH-18"),
    ("industrial", "sensor", "présence", "RL-PH-16"),
]
FAMILY_LABEL = {
    "RL-PH-01": "capteurs de pression aéronautiques (ici un tube de Pitot)", "RL-PH-02": "capteurs automobiles (ici une sonde lambda)", "RL-PH-03": "motoréducteurs",
    "RL-PH-04": "moteurs électriques", "RL-PH-05": "connecteurs multibroches", "RL-PH-06": "calculateurs automobiles", "RL-PH-07": "calculateurs embarqués",
    "RL-PH-08": "pompes centrifuges", "RL-PH-09": "joints haute pression", "RL-PH-11": "capteurs de vitesse de roue (ABS)", "RL-PH-12": "capteurs de pression des pneus",
    "RL-PH-13": "pompes vibratoires", "RL-PH-14": "pompes à huile", "RL-PH-15": "joints toriques d'étanchéité", "RL-PH-16": "détecteurs de présence inductifs",
    "RL-PH-17": "capteurs de niveau à flotteur", "RL-PH-18": "débitmètres", "RL-PH-19": "sondes de température", "RL-PH-20": "capteurs de pression à souder",
    "RL-PH-21": "sondes de température d'essai moteur", "RL-PH-22": "cartes de commande", "RL-PH-23": "cartes de puissance", "RL-PH-24": "cartes d'alimentation",
    "RL-PH-25": "cartes d'affichage", "RL-PH-26": "pompes rotatives à palettes", "RL-PH-27": "pompes doseuses péristaltiques", "RL-PH-28": "pompes de circulation",
    "RL-PH-29": "moteurs de broyeur", "RL-PH-30": "petits moteurs électriques", "RL-PH-31": "pompes hydrauliques d'avion", "RL-PH-32": "pompes à carburant d'avion",
    "RL-PH-33": "raccords de tube inox", "RL-PH-34": "flexibles hydrauliques",
}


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
UNASSIGNED = {"RL-PH-01": (["aeronautics"], ["sensor"]), "RL-PH-02": (["automotive"], ["sensor"]), "RL-PH-04": (["industrial"], ["motor"]),
              "RL-PH-08": (["industrial"], ["pump"]), "RL-PH-09": (["industrial"], ["accessory"])}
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

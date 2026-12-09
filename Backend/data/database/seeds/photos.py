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
RULES: list[tuple[str, str, str, str]] = [
    ("aeronautics", "accessory", "connecteur", "RL-PH-05"),
    ("aeronautics", "accessory", "joint", "RL-PH-09"),
    ("aeronautics", "electronic_board", "calculateur", "RL-PH-07"),
    ("aeronautics", "motor", "*", "RL-PH-04"),
    ("aeronautics", "sensor", "pression", "RL-PH-01"),
    ("automotive", "accessory", "connecteur", "RL-PH-05"),
    ("automotive", "electronic_board", "calculateur", "RL-PH-06"),
    ("automotive", "motor", "*", "RL-PH-03"),
    ("automotive", "sensor", "*", "RL-PH-02"),
    ("industrial", "accessory", "joint", "RL-PH-09"),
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

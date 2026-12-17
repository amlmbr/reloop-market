"""Jeu de démonstration : aucune valeur technique inventée, et rien qui contredise le libellé ou l'état de la référence (sans base ni conteneur)."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "Backend" / "data" / "database" / "seeds"), str(ROOT / "Backend" / "data" / "database")]

from dataset import build_world  # noqa: E402

pytestmark = pytest.mark.contract
PRODUCTS = build_world().products
NUMERIC = ("voltage", "flow_rate", "pressure", "power_w", "rotation_speed_rpm", "range", "power_supply", "dimensions", "connectors")
TYPE_BY_WORD = {"température": "temperature", "ntc": "temperature", "pression": "pressure", "pitot": "pressure", "niveau": "level", "débit": "flow", "présence": "presence", "vitesse": "speed"}


def test_no_technical_value_is_invented():
    assert [(p["sku"], k) for p in PRODUCTS for k in NUMERIC if p["attributes"].get(k) is not None] == []


def test_the_characteristics_match_the_label():
    wrong = []
    for p in PRODUCTS:
        low, attrs = p["name"].lower(), p["attributes"]
        if p["category"] == "sensor":
            expected = next((t for word, t in TYPE_BY_WORD.items() if word in low), "position")
            wrong += [(p["sku"], attrs["measurement_type"])] if attrs["measurement_type"] != expected else []
        if p["category"] == "accessory":
            wrong += [(p["sku"], attrs["accessory_type"])] if not low.startswith(attrs["accessory_type"]) else []
    assert wrong == []


def test_the_description_and_tags_do_not_contradict_the_condition():
    for p in PRODUCTS:
        states = {"reconditionné", "réemploi", "neuf de surplus"} & set(p["tags"])
        assert states == {{"refurbished": "reconditionné", "reused_tested": "réemploi", "new_surplus": "neuf de surplus"}[p["condition"]]}, p["sku"]
        assert ("reconditionn" in p["description"]) == (p["condition"] == "refurbished"), p["sku"]

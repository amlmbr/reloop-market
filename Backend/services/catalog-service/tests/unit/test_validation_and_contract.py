"""Validation des attributs par catégorie et conformité du schéma GraphQL au contrat Backend/contracts/graphql/catalog.graphql."""
from pathlib import Path

import pytest
from graphql import build_schema, find_breaking_changes, print_schema

from app.graphql.schema import build_schema as build_service_schema
from app.exceptions import ValidationFailure
from app.services.validation import validate_attributes, validate_price, validate_sku

CONTRACT = Path(__file__).resolve().parents[4] / "contracts" / "graphql" / "catalog.graphql"


def test_service_schema_matches_contract_both_ways():
    """Aucun changement cassant dans un sens ni dans l'autre : le service expose exactement le contrat."""
    contract = build_schema(CONTRACT.read_text(encoding="utf-8"))
    service = build_schema(print_schema(build_service_schema()._schema))
    assert [c.description for c in find_breaking_changes(contract, service)] == []
    assert [c.description for c in find_breaking_changes(service, contract)] == []


@pytest.mark.parametrize("cat,attrs", [
    ("pump", {"voltage": 230, "flow_rate": 150, "pressure": 15, "dimensions": {"length_mm": 100}}),
    ("electronic_board", {"manufacturer_reference": "MR-1", "connectors": ["J1"], "revision": "B"}),
    ("motor", {"voltage": 24, "power_w": 120, "rotation_speed_rpm": 3000}),
    ("sensor", {"measurement_type": "temperature", "range": "0-120 °C", "power_supply": "5 V"}),
    ("accessory", {"accessory_type": "joint"}),
])
def test_valid_attributes_per_category(cat, attrs):
    assert validate_attributes(cat, attrs)


@pytest.mark.parametrize("cat,attrs", [
    ("pump", {"voltage": 230}),
    ("pump", {"voltage": -1, "flow_rate": 1, "pressure": 1, "dimensions": {}}),
    ("electronic_board", {"manufacturer_reference": "x"}),
    ("sensor", {"measurement_type": "t"}),
    ("accessory", {}),
    ("toaster", {}),
])
def test_invalid_attributes_per_category(cat, attrs):
    with pytest.raises(ValidationFailure):
        validate_attributes(cat, attrs)


def test_sku_and_price_rules():
    assert validate_sku("RL-PMP-0100") == "RL-PMP-0100"
    for bad in ("rl-pmp", "A", "bad sku", "-X-1"):
        with pytest.raises(ValidationFailure):
            validate_sku(bad)
    assert validate_price(0) == 0
    with pytest.raises(ValidationFailure):
        validate_price(-1)


# ---- descripteurs commerciaux (secteur, famille, marque, référence fabricant) -------------------------------------------------------
def test_optional_descriptors_are_trimmed_and_bounded():
    from app.exceptions import ValidationFailure
    from app.services.validation import validate_optional_text
    assert validate_optional_text("brand", None) is None
    assert validate_optional_text("brand", "  Aerolis  ") == "Aerolis"
    with pytest.raises(ValidationFailure):
        validate_optional_text("brand", "m" * 81)
    with pytest.raises(ValidationFailure):
        validate_optional_text("equipment_family", "f" * 121)
    with pytest.raises(ValidationFailure):
        validate_optional_text("manufacturer_ref", "r" * 81)


# ---- référentiels : secteurs, catégories et natures sont des données ----------------------------------------------------------------
def test_sectors_are_data_an_unknown_one_is_refused_and_a_new_one_needs_no_code_change():
    import asyncio

    from app.exceptions import ValidationFailure
    from app.services.referentials import Referentials

    async def scenario():
        refs = Referentials()
        assert await refs.require("sector", "AERONAUTICS") == "aeronautics"
        with pytest.raises(ValidationFailure):
            await refs.require("sector", "space")
        await refs.create("sector", "space", "Spatial", "Space", 60)
        assert await refs.require("sector", "SPACE") == "space"
        await refs.change("sector", "space", {"active": False})
        with pytest.raises(ValidationFailure):
            await refs.require("sector", "space")                       # désactivé : plus proposé ni accepté
        order = [e["code"] for e in await refs.entries("sector")]
        assert order[:2] == ["automotive", "aeronautics"] and {"home_appliances", "agriculture", "construction"} <= set(order)

    asyncio.run(scenario())


def test_a_category_added_to_the_referential_accepts_free_attributes_without_inventing_requirements():
    from app.services.validation import validate_attributes
    assert validate_attributes("hydraulic_cylinder", {"stroke_mm": 250}, referenced=True) == {"stroke_mm": 250}


def test_an_unknown_value_is_stated_as_unknown_never_invented_and_never_silently_omitted():
    unknown = {"voltage": None, "flow_rate": None, "pressure": None, "dimensions": None}
    assert validate_attributes("pump", unknown) == unknown
    for refused in ({k: v for k, v in unknown.items() if k != "voltage"}, {**unknown, "voltage": 0}, {**unknown, "pressure": "beaucoup"}):
        with pytest.raises(ValidationFailure):
            validate_attributes("pump", refused)
    with pytest.raises(ValidationFailure):
        validate_attributes("sensor", {"measurement_type": "", "range": None, "power_supply": None})

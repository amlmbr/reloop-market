"""Schémas Pydantic des entrées du catalogue : attributs propres à chaque catégorie et format du SKU.

Doublon applicatif volontaire du validateur JSON Schema MongoDB : Pydantic rend des messages exploitables par l'API ;
le validateur MongoDB protège la collection contre tout autre chemin d'écriture.
"""
from __future__ import annotations

import re
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

CATEGORIES = ("pump", "electronic_board", "motor", "sensor", "accessory")
SKU_RE = re.compile(r"^[A-Z0-9][A-Z0-9-]{2,63}$")


class _Attrs(BaseModel):
    model_config = ConfigDict(extra="allow")


# Chaque champ doit être PRÉSENT, mais peut valoir None : « non renseigné » plutôt qu'une valeur inventée. Une valeur fournie reste contrôlée.
Positive = Annotated[int, Field(gt=0)]
Text = Annotated[str, Field(min_length=1)]


class PumpAttrs(_Attrs):
    voltage: Positive | None
    flow_rate: Positive | None
    pressure: Positive | None
    dimensions: dict[str, Any] | None


class BoardAttrs(_Attrs):
    manufacturer_reference: Text | None
    connectors: list[str] | None
    revision: Text | None


class MotorAttrs(_Attrs):
    voltage: Positive | None
    power_w: Positive | None
    rotation_speed_rpm: Positive | None


class SensorAttrs(_Attrs):
    measurement_type: Text | None
    range: Text | None
    power_supply: Text | None


class AccessoryAttrs(_Attrs):
    accessory_type: Text | None


ATTR_MODELS: dict[str, type[_Attrs]] = {"pump": PumpAttrs, "electronic_board": BoardAttrs, "motor": MotorAttrs,
                                        "sensor": SensorAttrs, "accessory": AccessoryAttrs}


class Sku(BaseModel):
    value: str

    @field_validator("value")
    @classmethod
    def _fmt(cls, v: str) -> str:
        if not SKU_RE.match(v):
            raise ValueError("SKU invalide (A-Z, 0-9 et tirets, 3 à 64 caractères)")
        return v

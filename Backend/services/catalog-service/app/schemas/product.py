"""Schémas Pydantic des entrées du catalogue : attributs propres à chaque catégorie et format du SKU.

Doublon applicatif volontaire du validateur JSON Schema MongoDB : Pydantic rend des messages exploitables par l'API ;
le validateur MongoDB protège la collection contre tout autre chemin d'écriture.
"""
from __future__ import annotations

import re
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

CATEGORIES = ("pump", "electronic_board", "motor", "sensor", "accessory")
SKU_RE = re.compile(r"^[A-Z0-9][A-Z0-9-]{2,63}$")


class _Attrs(BaseModel):
    model_config = ConfigDict(extra="allow")


class PumpAttrs(_Attrs):
    voltage: int = Field(gt=0)
    flow_rate: int = Field(gt=0)
    pressure: int = Field(gt=0)
    dimensions: dict[str, Any]


class BoardAttrs(_Attrs):
    manufacturer_reference: str = Field(min_length=1)
    connectors: list[str]
    revision: str = Field(min_length=1)


class MotorAttrs(_Attrs):
    voltage: int = Field(gt=0)
    power_w: int = Field(gt=0)
    rotation_speed_rpm: int = Field(gt=0)


class SensorAttrs(_Attrs):
    measurement_type: str = Field(min_length=1)
    range: str = Field(min_length=1)
    power_supply: str = Field(min_length=1)


class AccessoryAttrs(_Attrs):
    accessory_type: str = Field(min_length=1)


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

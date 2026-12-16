"""Types GraphQL d'entrée (filtres, création, modification) et conversion en dictionnaires pour la couche services."""
from __future__ import annotations

import enum
from datetime import datetime
from typing import Any, Optional

import strawberry
from strawberry.scalars import JSON

from .product_types import Category, Condition, Lifecycle, Nature, ProductStatus, Sector


@strawberry.input
class ProductFilter:
    search: Optional[str] = None
    category: Optional[Category] = None
    status: Optional[ProductStatus] = None
    lifecycle: Optional[Lifecycle] = None
    sector: Optional[Sector] = None
    nature: Optional[Nature] = None
    brand: Optional[str] = None
    tag: Optional[str] = None
    min_price_cents: Optional[int] = None
    max_price_cents: Optional[int] = None


@strawberry.input
class ImageInput:
    path: str
    alt: Optional[str] = None
    source: Optional[str] = None
    license: Optional[str] = None
    is_placeholder: bool = True
    credit: Optional[str] = None
    asset_id: Optional[str] = None
    representation: Optional[str] = None
    width: Optional[int] = None
    height: Optional[int] = None


@strawberry.input
class DocumentInput:
    path: str
    title: str
    doc_type: Optional[str] = None
    source: Optional[str] = None


@strawberry.input
class CompatibilityInput:
    equipment_model: str
    validated: bool
    source: Optional[str] = None
    verified_at: Optional[datetime] = None


@strawberry.input
class CreateProductInput:
    sku: str
    name: str
    category: Category
    price_cents: int
    attributes: JSON
    description: str = ""
    tags: list[str] = strawberry.field(default_factory=list)
    condition: Optional[Condition] = None
    sector: Optional[Sector] = None
    nature: Optional[Nature] = None
    equipment_family: Optional[str] = None
    brand: Optional[str] = None
    manufacturer_ref: Optional[str] = None
    compatibility: list[CompatibilityInput] = strawberry.field(default_factory=list)
    images: list[ImageInput] = strawberry.field(default_factory=list)
    documents: list[DocumentInput] = strawberry.field(default_factory=list)
    publish: bool = False


@strawberry.input
class UpdateProductInput:
    expected_version: int
    name: Optional[str] = None
    description: Optional[str] = None
    tags: Optional[list[str]] = None
    price_cents: Optional[int] = None
    condition: Optional[Condition] = None
    sector: Optional[Sector] = None
    nature: Optional[Nature] = None
    equipment_family: Optional[str] = None
    brand: Optional[str] = None
    manufacturer_ref: Optional[str] = None
    attributes: Optional[JSON] = None
    compatibility: Optional[list[CompatibilityInput]] = None
    images: Optional[list[ImageInput]] = None
    documents: Optional[list[DocumentInput]] = None
    publish: Optional[bool] = None


def dump_input(inp: Any) -> dict:
    """Entrée GraphQL -> dictionnaire (énumérations en valeur stockée). Les champs None d'UpdateProductInput signifient « inchangé »."""
    out = {}
    for k, v in vars(inp).items():
        if isinstance(v, enum.Enum):
            v = v.value
        elif isinstance(v, list):
            v = [_dump_item(i) for i in v]
        out[k] = v
    return out


def _dump_item(i: Any) -> Any:
    if hasattr(i, "__dict__") and not isinstance(i, (str, int, float, bool)):
        return {k: v for k, v in vars(i).items() if v is not None}
    return i

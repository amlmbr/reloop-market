"""Types GraphQL de sortie du catalogue (Strawberry) — conformes à Backend/contracts/graphql/catalog.graphql."""
from __future__ import annotations

import enum
from datetime import datetime
from typing import NewType, Optional

import strawberry
from strawberry.scalars import JSON


# ---- codes de référentiel : secteur, catégorie, nature (données, pas du code) -------------------------------------
# Scalaires et non énumérations : un administrateur ajoute une valeur sans redéployer. Les requêtes existantes restent valides : un littéral (AUTOMOTIVE) ou une chaîne sont acceptés.
Category = NewType("Category", str)
Sector = NewType("Sector", str)
Nature = NewType("Nature", str)


def _code(name: str, description: str):
    return strawberry.scalar(name=name, description=description, serialize=lambda v: str(v).upper(), parse_value=lambda v: str(v).strip().lower())


SCALAR_MAP = {
    Category: _code("Category", "Code d'une catégorie du référentiel, en majuscules (PUMP, MOTOR…)."),
    Sector: _code("Sector", "Code d'un secteur du référentiel, en majuscules (AUTOMOTIVE, AERONAUTICS…)."),
    Nature: _code("Nature", "Code d'une nature de produit du référentiel (PART, MOTOR, EQUIPMENT, MATERIAL)."),
}


# ---- enums (nom GraphQL en MAJUSCULES, valeur stockée en minuscules) ---------------------------------------------
@strawberry.enum
class ProductStatus(enum.Enum):
    ACTIVE = "active"
    INACTIVE = "inactive"


@strawberry.enum
class Lifecycle(enum.Enum):
    DRAFT = "draft"
    PUBLISHED = "published"


@strawberry.enum
class Condition(enum.Enum):
    REFURBISHED = "refurbished"
    REUSED_TESTED = "reused_tested"
    NEW_SURPLUS = "new_surplus"
    USED = "used"                       # occasion


@strawberry.enum
class ProductSort(enum.Enum):
    NAME_ASC = "NAME_ASC"
    NAME_DESC = "NAME_DESC"
    PRICE_ASC = "PRICE_ASC"
    PRICE_DESC = "PRICE_DESC"
    UPDATED_DESC = "UPDATED_DESC"
    SKU_ASC = "SKU_ASC"


@strawberry.enum
class AvailabilityStatus(enum.Enum):
    IN_STOCK = "IN_STOCK"
    LOW = "LOW"
    OUT_OF_STOCK = "OUT_OF_STOCK"


# ---- types -----------------------------------------------------------------------------------------------------
@strawberry.type(description="Disponibilité agrégée, lue dans stock-service à la demande (jamais stockée dans le catalogue).")
class Availability:
    quantity_available: int
    status: AvailabilityStatus


@strawberry.type
class ImageRef:
    path: str
    alt: Optional[str]
    source: Optional[str]
    license: Optional[str]
    is_placeholder: bool
    # Provenance et nature de l'image (ajoutées le 2026-11-23, facultatives) : `representation` = « instance » (photo de l'exemplaire), « model » (photo du modèle exact),
    # « family » (photo illustrative d'une FAMILLE de pièces, qui ne montre pas la pièce vendue) ; `credit` = attribution à afficher ; `asset_id` = identifiant du manifest.
    credit: Optional[str] = None
    asset_id: Optional[str] = None
    representation: Optional[str] = None
    width: Optional[int] = None
    height: Optional[int] = None


@strawberry.type
class DocumentRef:
    path: str
    title: str
    doc_type: Optional[str]
    source: Optional[str]


@strawberry.type
class Compatibility:
    equipment_model: str
    validated: bool
    source: Optional[str]
    verified_at: Optional[datetime]


@strawberry.type
class Product:
    product_id: int
    sku: str
    name: str
    category: Category
    description: str
    tags: list[str]
    price_cents: int
    currency: str
    status: ProductStatus
    lifecycle: Lifecycle
    condition: Optional[Condition]
    sector: Optional[Sector]
    nature: Optional[Nature]
    equipment_family: Optional[str]
    brand: Optional[str]
    manufacturer_ref: Optional[str]
    attributes: JSON
    compatibility: list[Compatibility]
    images: list[ImageRef]
    documents: list[DocumentRef]
    published_at: Optional[datetime]
    archived_at: Optional[datetime]
    created_at: datetime
    updated_at: datetime
    version: int
    is_synthetic: bool

    @strawberry.field(description="Null avec une erreur STOCK_UNAVAILABLE si le stock est injoignable : inconnu, pas zéro.")
    async def availability(self, info: strawberry.Info) -> Optional[Availability]:
        return await info.context.availability.load(self.product_id)

    @strawberry.field(description="Autres références publiées partageant au moins un modèle d'équipement validé (6 au plus).")
    async def compatible_products(self, info: strawberry.Info) -> list[Product]:
        models = tuple(sorted(c.equipment_model for c in self.compatibility if c.validated))
        return await info.context.compatible.load((self.product_id, models))


@strawberry.type
class ProductPage:
    items: list[Product]
    total: int
    page: int
    page_size: int


@strawberry.type
class DeleteResult:
    product_id: int
    deleted: bool


def to_product(d: dict) -> Product:
    """Document MongoDB -> type GraphQL."""
    return Product(
        product_id=d["product_id"], sku=d["sku"], name=d["name"], category=d["category"], description=d["description"],
        tags=d["tags"], price_cents=d["price_cents"], currency=d["currency"], status=ProductStatus(d["status"]),
        lifecycle=Lifecycle(d["lifecycle"]), condition=Condition(d["condition"]) if d.get("condition") else None,
        sector=d.get("sector"), nature=d.get("nature"), equipment_family=d.get("equipment_family"), brand=d.get("brand"),
        manufacturer_ref=d.get("manufacturer_ref"), attributes=d["attributes"],
        compatibility=[Compatibility(equipment_model=c["equipment_model"], validated=c["validated"], source=c.get("source"),
                                     verified_at=c.get("verified_at")) for c in d.get("compatibility", [])],
        images=[ImageRef(path=i["path"], alt=i.get("alt"), source=i.get("source"), license=i.get("license"), is_placeholder=i["is_placeholder"], credit=i.get("credit"),
                         asset_id=i.get("asset_id"), representation=i.get("representation"), width=i.get("width"), height=i.get("height")) for i in d.get("images", [])],
        documents=[DocumentRef(path=x["path"], title=x["title"], doc_type=x.get("doc_type"), source=x.get("source"))
                   for x in d.get("documents", [])],
        published_at=d.get("published_at"), archived_at=d.get("archived_at"), created_at=d["created_at"],
        updated_at=d["updated_at"], version=d["version"], is_synthetic=d.get("is_synthetic", False))

"""Catalogue PUBLIÉ, lisible sans connexion (ADR-041). Lecture seule, projection explicite.

  GET /v1/catalog/public/products            recherche et filtres, 24 références au plus par page
  GET /v1/catalog/public/products/{id}       une fiche publiée
  GET /v1/catalog/public/referentials        secteurs, catégories et natures actifs, avec le nombre de références publiées

Règles : seules les références PUBLIÉES et ACTIVES existent pour ces routes (un brouillon ou une référence retirée répond 404, comme une référence inconnue). Les champs renvoyés sont
énumérés ici un par un : un champ ajouté au document MongoDB ne devient jamais public par accident. Ni disponibilité ni quantité (elles exigent un jeton), ni version, ni champs internes.
Aucune identité n'est lue : un jeton éventuel est ignoré, il n'ouvre rien de plus.
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request

from ..services.catalog_service import SORT_NAMES
from .images import problem

router = APIRouter(prefix="/v1/catalog/public", tags=["public"])

MAX_PAGE_SIZE = 24
MAX_SEARCH = 100
_IMAGE = {"path": "path", "alt": "alt", "source": "source", "license": "license", "credit": "credit", "asset_id": "assetId", "representation": "representation",
          "width": "width", "height": "height", "is_placeholder": "isPlaceholder"}
_PRODUCT = {"product_id": "productId", "sku": "sku", "name": "name", "category": "category", "sector": "sector", "nature": "nature", "condition": "condition",
            "description": "description", "price_cents": "priceCents", "currency": "currency", "attributes": "attributes", "equipment_family": "equipmentFamily",
            "brand": "brand", "manufacturer_ref": "manufacturerRef", "is_synthetic": "isSynthetic"}


def public_product(d: dict) -> dict[str, Any]:
    """Projection publique : mêmes noms et mêmes écritures de codes que l'API GraphQL (catégorie, secteur, état en majuscules)."""
    out: dict[str, Any] = {wire: d.get(field) for field, wire in _PRODUCT.items()}
    for key in ("category", "sector", "nature", "condition"):
        out[key] = out[key].upper() if out[key] else None
    out["isSynthetic"] = bool(out["isSynthetic"])
    out["images"] = [{wire: i.get(field) for field, wire in _IMAGE.items()} for i in d.get("images", [])]
    out["compatibility"] = [{"equipmentModel": c["equipment_model"], "validated": c["validated"], "source": c.get("source"),
                             "verifiedAt": c["verified_at"].isoformat() if c.get("verified_at") else None} for c in d.get("compatibility", [])]
    out["documents"] = [{"path": x["path"], "title": x["title"], "docType": x.get("doc_type"), "source": x.get("source")} for x in d.get("documents", [])]
    return out


def _visible(d: dict | None) -> bool:
    return d is not None and d.get("lifecycle") == "published" and d.get("status") == "active"


@router.get("/products")
async def products(request: Request, search: str = "", sector: str = "", category: str = "", nature: str = "", sort: str = "NAME_ASC", page: int = 1, page_size: int = 12) -> dict:
    if page < 1 or page > 1000 or not 1 <= page_size <= MAX_PAGE_SIZE:
        raise problem(422, "invalid", f"1 ≤ page ≤ 1000 et 1 ≤ page_size ≤ {MAX_PAGE_SIZE}")
    if len(search) > MAX_SEARCH or sort not in SORT_NAMES:
        raise problem(422, "invalid", f"search : {MAX_SEARCH} caractères au plus ; sort : {', '.join(SORT_NAMES)}")
    flt = {"search": search.strip(), "sector": sector.strip().lower(), "category": category.strip().lower(), "nature": nature.strip().lower()}
    items, total = await request.app.state.service.list(flt, sort, page, page_size, True)        # True : publié et actif seulement, quels que soient les filtres
    return {"items": [public_product(d) for d in items], "total": total, "page": page, "page_size": page_size}


@router.get("/products/{product_id}")
async def product(request: Request, product_id: int) -> dict:
    d = await request.app.state.service.get(product_id)
    if not _visible(d):
        raise problem(404, "not_found", "Référence introuvable")
    return public_product(d)


@router.get("/referentials")
async def referentials(request: Request) -> dict:
    service = request.app.state.service
    counts = await service.published_by_sector()
    rows = [r for r in await service.referentials.entries() if r.get("active", True)]
    def entry(r: dict) -> dict:
        out = {"code": r["code"].upper(), "label": r["label"], "labelEn": r.get("label_en") or r["label"], "priority": r.get("priority", 100), "active": True}
        if r["kind"] == "sector":
            out["productCount"] = counts.get(r["code"], 0)
        return out
    ordered = sorted(rows, key=lambda r: (r.get("priority", 100), r["code"]))
    return {f"{kind}s" if kind != "category" else "categories": [entry(r) for r in ordered if r["kind"] == kind] for kind in ("sector", "category", "nature")}

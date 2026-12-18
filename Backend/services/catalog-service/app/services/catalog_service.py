"""Règles métier du catalogue : validation, publication, archivage, suppression d'un brouillon jamais commandé.

Le service décide ; le repository (MongoDB) persiste. Les résolveurs GraphQL ne font que déléguer ici.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from ..exceptions import Conflict, NotDeletable, NotFound
from ..repositories.catalog_repository import CatalogRepository
from .ports import ReferenceChecker
from .referentials import Referentials
from .validation import validate_attributes, validate_name, validate_optional_text, validate_price, validate_sku


def now() -> datetime:
    return datetime.now(timezone.utc)


# Tris proposés (les mêmes que l'énumération GraphQL ProductSort).
SORT_NAMES = ("NAME_ASC", "NAME_DESC", "PRICE_ASC", "PRICE_DESC", "UPDATED_DESC", "SKU_ASC")


class CatalogService:
    def __init__(self, repo: CatalogRepository, checker: ReferenceChecker | None, referentials: Referentials | None = None):
        self.repo = repo
        self.checker = checker
        self.referentials = referentials or Referentials()

    # -- lecture ------------------------------------------------------------------------------------------
    async def list(self, flt: dict, sort: str, page: int, page_size: int, customer_view: bool) -> tuple[list[dict], int]:
        return await self.repo.find_page(flt, sort, page, page_size, customer_view)

    async def get(self, product_id: int) -> dict | None:
        return await self.repo.get(product_id)

    async def get_many(self, product_ids: list[int]) -> list[dict]:
        """Les références trouvées, dans l'ordre demandé et sans doublon ; une seule lecture."""
        found = {d["product_id"]: d for d in await self.repo.get_many(product_ids)} if product_ids else {}
        return [found[i] for i in dict.fromkeys(product_ids) if i in found]

    async def compatible_with(self, wanted: list[tuple[int, tuple[str, ...]]], limit: int = 6) -> list[list[dict]]:
        """Pour chaque (référence, ses modèles validés) : les AUTRES références vendables partageant un modèle. Une lecture pour le lot."""
        models = sorted({m for _, own in wanted for m in own})
        found = await self.repo.find_sharing_models(models) if models else []
        shared = [(d, {c["equipment_model"] for c in d.get("compatibility", []) if c["validated"]}) for d in found]
        return [[d for d, theirs in shared if d["product_id"] != product_id and theirs.intersection(own)][:limit] for product_id, own in wanted]

    async def published_by_sector(self) -> dict[str, int]:
        """Nombre de références publiées et actives par secteur : ce qui est réellement PRÉSENT au catalogue."""
        return await self.repo.published_by_sector()

    # -- écriture -------------------------------------------------------------------------------------------
    async def create(self, data: dict) -> dict:
        sku = validate_sku(data["sku"])
        name = validate_name(data["name"])
        price = validate_price(data["price_cents"])
        category = await self.referentials.require("category", data["category"])
        sector = await self.referentials.require("sector", data["sector"]) if data.get("sector") else None
        nature = await self.referentials.require("nature", data.get("nature") or ("motor" if category == "motor" else "part"))
        attrs = validate_attributes(category, data["attributes"], referenced=True)
        ts = now()
        publish = data.get("publish", False)
        doc = {
            "product_id": await self.repo.next_product_id(), "sku": sku, "name": name, "category": category, "nature": nature,
            "description": data.get("description", ""), "tags": sorted(set(data.get("tags", []))), "price_cents": price,
            "currency": "EUR", "status": "active", "lifecycle": "published" if publish else "draft",
            "attributes": attrs, "compatibility": data.get("compatibility", []), "images": data.get("images", []),
            "documents": data.get("documents", []), "published_at": ts if publish else None, "archived_at": None,
            "created_at": ts, "updated_at": ts, "indexed_at": None, "version": 1, "is_synthetic": False,
        }
        if data.get("condition"):
            doc["condition"] = data["condition"]
        if sector:
            doc["sector"] = sector
        for k in ("equipment_family", "brand", "manufacturer_ref"):
            v = validate_optional_text(k, data.get(k))
            if v is not None:
                doc[k] = v
        if doc["images"]:
            doc["images_curated"] = True                # images choisies à la création : le réensemencement ne les remplace pas
        await self.repo.insert(doc)
        return doc

    async def update(self, product_id: int, data: dict, expected_version: int) -> dict:
        current = await self.repo.get(product_id)
        if current is None:
            raise NotFound(str(product_id))
        sets: dict[str, Any] = {}
        if data.get("name") is not None:
            sets["name"] = validate_name(data["name"])
        if data.get("description") is not None:
            sets["description"] = data["description"]
        if data.get("tags") is not None:
            sets["tags"] = sorted(set(data["tags"]))
        if data.get("price_cents") is not None:
            sets["price_cents"] = validate_price(data["price_cents"])
        if data.get("condition") is not None:
            sets["condition"] = data["condition"]
        for kind in ("sector", "nature"):
            if data.get(kind):
                sets[kind] = await self.referentials.require(kind, data[kind])
        for k in ("equipment_family", "brand", "manufacturer_ref"):
            if data.get(k) is not None:
                sets[k] = validate_optional_text(k, data[k])
        if data.get("attributes") is not None:
            sets["attributes"] = validate_attributes(current["category"], data["attributes"], referenced=True)
        for k in ("compatibility", "images", "documents"):
            if data.get(k) is not None:
                sets[k] = data[k]
        if data.get("images") is not None:
            sets["images_curated"] = True
        if data.get("publish") and current["lifecycle"] == "draft":
            sets["lifecycle"], sets["published_at"] = "published", now()
        sets["updated_at"] = now()
        res = await self.repo.update_versioned(product_id, expected_version, sets)
        if res is None:
            raise Conflict(f"version obsolète (attendue {expected_version}, actuelle {current['version']})")
        return res

    async def archive(self, product_id: int, expected_version: int) -> dict:
        current = await self.repo.get(product_id)
        if current is None:
            raise NotFound(str(product_id))
        if current["status"] == "inactive":
            return current  # idempotent
        res = await self.repo.archive_versioned(product_id, expected_version, now())
        if res is None:
            raise Conflict(f"version obsolète (attendue {expected_version}, actuelle {current['version']})")
        return res

    async def restore(self, product_id: int, expected_version: int) -> dict:
        """Désarchive : le produit redevient actif (donc visible au catalogue s'il est publié). Idempotent : un produit déjà actif est renvoyé tel quel."""
        current = await self.repo.get(product_id)
        if current is None:
            raise NotFound(str(product_id))
        if current["status"] == "active":
            return current
        res = await self.repo.restore_versioned(product_id, expected_version, now())
        if res is None:
            raise Conflict(f"version obsolète (attendue {expected_version}, actuelle {current['version']})")
        return res

    async def delete_draft(self, product_id: int) -> None:
        current = await self.repo.get(product_id)
        if current is None:
            raise NotFound(str(product_id))
        if current["lifecycle"] != "draft" or current.get("published_at") is not None:
            raise NotDeletable("référence publiée (ou l'ayant été) : à archiver, pas à supprimer")
        if self.checker is None:
            raise NotDeletable("vérification « déjà commandée » impossible (orders-service non configuré) : suppression refusée")
        try:
            ordered = await self.checker.is_product_ordered(product_id)
        except Exception as e:  # fail closed
            raise NotDeletable("vérification « déjà commandée » impossible (orders-service injoignable) : suppression refusée") from e
        if ordered:
            raise NotDeletable("référence déjà commandée : à archiver, pas à supprimer")
        if await self.repo.delete_draft(product_id) != 1:
            raise Conflict("la référence a changé pendant la suppression")

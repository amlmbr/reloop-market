"""Accès MongoDB à la bibliothèque d'images (`media`) et à l'usage qu'en font les fiches produit. Les règles sont dans services/library.py."""
from __future__ import annotations

import re
from typing import Any

from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

_SEARCHED = ("title", "description", "alt", "manufacturer", "model", "author")


def query_of(filters: dict[str, Any]) -> dict[str, Any]:
    """Filtres de la bibliothèque -> requête MongoDB. La recherche libre est échappée : une saisie ne devient jamais une expression."""
    query: dict[str, Any] = {}
    if filters.get("sector"):
        query["sectors"] = filters["sector"]
    if filters.get("category"):
        query["categories"] = filters["category"]
    for field in ("representation", "manufacturer", "model"):
        if filters.get(field):
            query[field] = filters[field]
    if filters.get("q"):
        pattern = {"$regex": re.escape(filters["q"]), "$options": "i"}
        query["$or"] = [{field: pattern} for field in _SEARCHED]
    return query


class MediaRepository:
    def __init__(self, db):
        self.media = db["media"]
        self.catalog = db["catalog"]

    async def get(self, image_id: str) -> dict | None:
        return await self.media.find_one({"_id": image_id})

    async def insert(self, doc: dict) -> bool:
        """Faux si l'image existe déjà (même contenu) : l'existante est gardée telle quelle."""
        try:
            await self.media.insert_one(dict(doc))
        except DuplicateKeyError:
            return False
        return True

    async def update(self, image_id: str, sets: dict) -> dict | None:
        return await self.media.find_one_and_update({"_id": image_id}, {"$set": sets}, return_document=ReturnDocument.AFTER)

    async def delete(self, image_id: str) -> None:
        await self.media.delete_one({"_id": image_id})

    async def find(self, filters: dict, page: int, page_size: int) -> tuple[list[dict], int]:
        query = query_of(filters)
        total = await self.media.count_documents(query)
        cursor = self.media.find(query).sort([("created_at", -1), ("_id", 1)]).skip((page - 1) * page_size).limit(page_size)
        return [d async for d in cursor], total

    async def facets(self) -> dict[str, list[str]]:
        return {"manufacturers": sorted(v for v in await self.media.distinct("manufacturer") if v), "models": sorted(v for v in await self.media.distinct("model") if v)}

    async def used_by(self, image_id: str, path: str) -> list[int]:
        """Identifiants des produits qui affichent cette image (par référence à la bibliothèque ou par son adresse)."""
        cursor = self.catalog.find({"$or": [{"images.library_id": image_id}, {"images.path": path}]}, {"product_id": 1, "_id": 0})
        return sorted([d["product_id"] async for d in cursor])

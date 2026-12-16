"""Accès MongoDB aux référentiels (secteurs, catégories, natures). Les règles sont dans services/referentials.py."""
from __future__ import annotations

from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from ..exceptions import Conflict


class ReferentialRepository:
    def __init__(self, db):
        self.collection = db["referentials"]

    async def all(self) -> list[dict]:
        return [d async for d in self.collection.find({})]

    async def add_missing(self, entry: dict) -> None:
        await self.collection.update_one({"_id": entry["_id"]}, {"$setOnInsert": entry}, upsert=True)

    async def insert(self, entry: dict) -> None:
        try:
            await self.collection.insert_one(dict(entry))
        except DuplicateKeyError as e:
            raise Conflict("ce code existe déjà") from e

    async def update(self, key: str, sets: dict) -> dict | None:
        if not sets:
            return await self.collection.find_one({"_id": key})
        return await self.collection.find_one_and_update({"_id": key}, {"$set": sets}, return_document=ReturnDocument.AFTER)

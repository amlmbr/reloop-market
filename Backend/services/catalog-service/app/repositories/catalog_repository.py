"""Accès MongoDB du catalogue (propriétaire exclusif de reloop_catalog).

- product_id : compteur atomique `$inc` (jamais max()+1) ; un échec d'insertion laisse un trou, ce qui est accepté.
- Concurrence optimiste : `version` est vérifiée à chaque modification/archivage.
- Aucun stock n'est lu ni écrit ici. Les règles métier (validation, publication, suppression) sont dans CatalogService.
"""
from __future__ import annotations

import re
from typing import Any

from bson import Int64
from pymongo import ReturnDocument
from pymongo.asynchronous.database import AsyncDatabase
from pymongo.errors import DuplicateKeyError, WriteError

from ..exceptions import Conflict, ValidationFailure

SORTS = {"NAME_ASC": [("name", 1)], "NAME_DESC": [("name", -1)], "PRICE_ASC": [("price_cents", 1), ("product_id", 1)],
         "PRICE_DESC": [("price_cents", -1), ("product_id", 1)], "UPDATED_DESC": [("updated_at", -1), ("product_id", 1)], "SKU_ASC": [("sku", 1)]}


class CatalogRepository:
    def __init__(self, db: AsyncDatabase):
        self.catalog = db["catalog"]
        self.counters = db["counters"]

    # -- lecture ------------------------------------------------------------------------------------------
    async def find_page(self, flt: dict, sort: str, page: int, page_size: int, customer_view: bool) -> tuple[list[dict], int]:
        query: dict[str, Any] = {}
        for src, dst in (("category", "category"), ("status", "status"), ("lifecycle", "lifecycle"), ("sector", "sector"), ("nature", "nature"), ("brand", "brand")):
            if flt.get(src):
                query[dst] = flt[src]
        if flt.get("tag"):
            query["tags"] = flt["tag"]
        price: dict[str, int] = {}
        if flt.get("min_price_cents") is not None:
            price["$gte"] = flt["min_price_cents"]
        if flt.get("max_price_cents") is not None:
            price["$lte"] = flt["max_price_cents"]
        if price:
            query["price_cents"] = price
        if customer_view:  # un client ne voit que le catalogue publié et actif, quels que soient ses filtres
            query["lifecycle"], query["status"] = "published", "active"
        if flt.get("search"):
            # Référence (SKU) ou référence fabricant d'abord : préfixe, sans casse. L'index texte découpe « RL-TST-…-E2E-… » en mots et ramènerait tout produit qui en partage UN seul,
            # en noyant la référence demandée. Il ne sert donc que si aucune référence ne commence par la saisie (recherche par nom ou description). Une saisie en « RL- » est une référence
            # ReLoop : elle ne retombe jamais sur la recherche par mots, même si rien de visible ne correspond (référence inconnue, ou brouillon caché au client).
            s = flt["search"].strip()
            prefix = {"$regex": f"^{re.escape(s)}", "$options": "i"}
            by_reference = [{"sku": prefix}, {"manufacturer_ref": prefix}]
            if s and (s.upper().startswith("RL-") or await self.catalog.count_documents({**query, "$or": by_reference}, limit=1)):
                query["$or"] = by_reference
            else:
                # `$text` dans un `$or` exige que chaque autre clause soit indexée (index `sku_unique`, `manufacturer_ref`).
                query["$or"] = [{"$text": {"$search": s}}, *by_reference]
        total = await self.catalog.count_documents(query)
        cursor = self.catalog.find(query).sort(SORTS[sort]).skip((page - 1) * page_size).limit(page_size)
        return [d async for d in cursor], total

    async def published_by_sector(self) -> dict[str, int]:
        cursor = await self.catalog.aggregate([{"$match": {"lifecycle": "published", "status": "active", "sector": {"$exists": True}}}, {"$group": {"_id": "$sector", "n": {"$sum": 1}}}])
        return {row["_id"]: row["n"] async for row in cursor}

    async def get(self, product_id: int) -> dict | None:
        return await self.catalog.find_one({"product_id": product_id})

    async def get_many(self, product_ids: list[int]) -> list[dict]:
        return [d async for d in self.catalog.find({"product_id": {"$in": product_ids}})]

    async def find_sharing_models(self, models: list[str]) -> list[dict]:
        """Références publiées et actives ayant une compatibilité VALIDÉE avec l'un des modèles : une seule requête pour tout un lot."""
        query = {"compatibility": {"$elemMatch": {"equipment_model": {"$in": models}, "validated": True}}, "status": "active", "lifecycle": "published"}
        return [d async for d in self.catalog.find(query).sort([("product_id", 1)])]

    # -- écriture -------------------------------------------------------------------------------------------
    async def next_product_id(self) -> int:
        doc = await self.counters.find_one_and_update({"_id": "product_id"}, {"$inc": {"seq": Int64(1)}}, upsert=True,
                                                      return_document=ReturnDocument.AFTER)
        return int(doc["seq"])

    async def insert(self, doc: dict) -> None:
        try:
            await self.catalog.insert_one(doc)
        except DuplicateKeyError as e:
            raise Conflict(f"SKU déjà utilisé : {doc['sku']}") from e
        except WriteError as e:
            raise ValidationFailure([f"refusé par le validateur MongoDB : {e.details.get('errmsg', e)}"]) from e

    async def update_versioned(self, product_id: int, expected_version: int, sets: dict[str, Any]) -> dict | None:
        """Applique `sets` si la version attendue est toujours la bonne ; renvoie le document mis à jour ou None (version obsolète)."""
        try:
            return await self.catalog.find_one_and_update({"product_id": product_id, "version": expected_version},
                                                          {"$set": sets, "$inc": {"version": 1}},
                                                          return_document=ReturnDocument.AFTER)
        except WriteError as e:
            raise ValidationFailure([f"refusé par le validateur MongoDB : {e.details.get('errmsg', e)}"]) from e

    async def archive_versioned(self, product_id: int, expected_version: int, ts) -> dict | None:
        return await self.catalog.find_one_and_update(
            {"product_id": product_id, "version": expected_version},
            {"$set": {"status": "inactive", "archived_at": ts, "updated_at": ts}, "$inc": {"version": 1}},
            return_document=ReturnDocument.AFTER)

    async def restore_versioned(self, product_id: int, expected_version: int, ts) -> dict | None:
        """Remet un produit archivé en `active` (visible au catalogue s'il est publié) ; la version augmente, l'historique du produit est conservé."""
        return await self.catalog.find_one_and_update(
            {"product_id": product_id, "version": expected_version},
            {"$set": {"status": "active", "archived_at": None, "updated_at": ts}, "$inc": {"version": 1}},
            return_document=ReturnDocument.AFTER)

    async def delete_draft(self, product_id: int) -> int:
        """Supprime le brouillon jamais publié ; renvoie le nombre de documents supprimés."""
        res = await self.catalog.delete_one({"product_id": product_id, "lifecycle": "draft", "published_at": None})
        return res.deleted_count

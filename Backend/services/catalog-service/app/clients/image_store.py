"""Stockage des photographies de produits : compartiment `product-images` de MinIO (ADR-038), SÉPARÉ des zones du data lake.

Le compte utilisé n'a de droits que sur ce compartiment (Backend/data/minio/images-policy.json) : il ne peut ni lire ni écrire le lac, et le compte du pipeline ne peut
pas lire les photographies. Les appels du SDK sont bloquants : ils sont exécutés hors de la boucle d'événements.
"""
from __future__ import annotations

import asyncio
import io
from typing import Protocol

from minio import Minio
from minio.error import S3Error


class ImageStorePort(Protocol):
    async def put(self, key: str, data: bytes, content_type: str) -> None: ...

    async def get(self, key: str) -> bytes | None: ...

    async def delete(self, key: str) -> None: ...

    async def available(self) -> bool: ...


class MinioImageStore:
    def __init__(self, endpoint: str, access_key: str, secret_key: str, bucket: str, secure: bool = False):
        self.bucket = bucket
        self._client = Minio(endpoint, access_key=access_key, secret_key=secret_key, secure=secure)

    async def put(self, key: str, data: bytes, content_type: str) -> None:
        await asyncio.to_thread(lambda: self._client.put_object(self.bucket, key, io.BytesIO(data), len(data), content_type=content_type))

    async def get(self, key: str) -> bytes | None:
        def read() -> bytes | None:
            try:
                response = self._client.get_object(self.bucket, key)
            except S3Error as e:
                if e.code in ("NoSuchKey", "NoSuchBucket"):
                    return None
                raise
            try:
                return response.read()
            finally:
                response.close()
                response.release_conn()
        return await asyncio.to_thread(read)

    async def delete(self, key: str) -> None:
        await asyncio.to_thread(lambda: self._client.remove_object(self.bucket, key))

    async def available(self) -> bool:
        try:
            return bool(await asyncio.to_thread(lambda: self._client.bucket_exists(self.bucket)))
        except Exception:  # noqa: BLE001 : MinIO arrêté ou injoignable
            return False

"""catalog-service : API GraphQL du catalogue (FastAPI + Strawberry). Contrat : Backend/contracts/graphql/catalog.graphql."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from urllib.parse import quote

from fastapi import FastAPI
from pymongo import AsyncMongoClient

from .clients.image_store import ImageStorePort, MinioImageStore
from .clients.stock_grpc import StockGrpc
from .core.config import Settings, get_settings
from .core.logging_config import configure_logging
from .core.middleware import CorrelationMiddleware
from .graphql.context import make_context_getter
from .graphql.schema import build_schema
from .repositories.catalog_repository import CatalogRepository
from .repositories.media_repository import MediaRepository
from .repositories.referential_repository import ReferentialRepository
from .routers import health, images, library, public
from .routers.catalog_graphql import GRAPHQL_PREFIX, build_graphql_router
from .security import TokenValidator
from .services.catalog_service import CatalogService
from .services.ports import ReferenceChecker
from .services.referentials import Referentials


def create_app(settings: Settings | None = None, validator: TokenValidator | None = None,
               checker: ReferenceChecker | None = None, image_store: ImageStorePort | None = None) -> FastAPI:
    settings = settings or get_settings()
    validator = validator or TokenValidator(settings.issuer, settings.audience, settings.allowed_algorithms,
                                            settings.leeway_seconds, jwks_url=settings.jwks_url)
    schema = build_schema(settings.max_query_depth)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        uri = (f"mongodb://{quote(settings.mongo_user)}:{quote(settings.mongo_password, safe='')}@{settings.mongo_host}:"
               f"{settings.mongo_port}/{settings.mongo_db}?authSource={settings.mongo_db}")
        client = AsyncMongoClient(uri, tz_aware=True, serverSelectionTimeoutMS=3000)
        app.state.mongo = client
        referentials = Referentials(ReferentialRepository(client[settings.mongo_db]))
        try:
            await referentials.ensure_defaults()            # amorçage : ne réécrit jamais une entrée existante
        except Exception:  # noqa: BLE001 : base pas encore joignable ; l'amorçage sera refait à la première lecture
            logging.getLogger("reloop.catalog").warning("référentiels non amorcés au démarrage")
        app.state.service = CatalogService(CatalogRepository(client[settings.mongo_db]), checker, referentials)
        app.state.media = MediaRepository(client[settings.mongo_db])
        app.state.images = image_store if image_store is not None else (
            MinioImageStore(settings.minio_endpoint, settings.minio_access_key, settings.minio_secret_key, settings.images_bucket, settings.minio_secure)
            if settings.minio_endpoint and settings.minio_access_key and settings.minio_secret_key else None)   # ADR-038 : absent => l'envoi d'image répond 503
        app.state.stock = StockGrpc(settings.stock_grpc_target, ca_file=settings.stock_grpc_ca,
                                    cert_file=settings.stock_grpc_cert, key_file=settings.stock_grpc_key) if settings.stock_grpc_target else None
        if app.state.stock:
            app.state.stock.start_warmup()                  # canal déjà joint quand la première lecture de disponibilité arrive (voir StockGrpc.start_warmup)
        yield
        if app.state.stock:
            await app.state.stock.close()
        await client.close()

    app = FastAPI(title="ReLoop catalog-service", version="1.0.0", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.settings = settings
    app.state.validator = validator
    app.add_middleware(CorrelationMiddleware)
    app.include_router(build_graphql_router(schema, make_context_getter(validator, settings), settings.enable_graphiql), prefix=GRAPHQL_PREFIX)
    app.include_router(health.router)
    images.install(app)                                  # routes des photographies (ADR-038) et leur format d'erreur
    app.include_router(library.router)                   # bibliothèque d'images et référentiels (même format d'erreur)
    app.include_router(public.router)                    # catalogue publié lisible sans connexion (ADR-041)
    return app


def app_factory() -> FastAPI:  # uvicorn --factory app.main:app_factory
    configure_logging()
    return create_app()

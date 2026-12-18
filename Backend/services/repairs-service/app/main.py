"""repairs-service : demandes de réparation, correspondance expliquée, validation utilisateur, réservation d'exemplaires.
Contrat : Backend/contracts/openapi/reloop-api.v1.yaml (tag repairs). L'identité vient UNIQUEMENT du jeton Keycloak validé (aucun en-tête X-User n'est lu)."""
from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI
from psycopg_pool import ConnectionPool

from .clients.mailer import Mailer
from .clients.neighbours import Neighbours
from .core.config import Settings, get_settings
from .core.logging_config import configure_logging
from .core.middleware import CorrelationMetricsMiddleware
from .core.watcher import auto_match_loop
from .exceptions.handlers import register_exception_handlers
from .repositories.repair_repository import RepairRepository
from .routers import health
from .routers.recommendations import build_recommendations_router
from .routers.repairers import build_repairers_router
from .routers.repairs import build_repairs_router
from .security import TokenValidator
from .security.dependencies import make_require
from .services.recommendation_service import RecommendationService
from .services.repairer_service import RepairerService
from .services.repair_service import RepairService


def create_app(settings: Settings | None = None, validator: TokenValidator | None = None, service: RepairService | None = None,
               recommendations: RecommendationService | None = None, repairers: RepairerService | None = None) -> FastAPI:
    settings = settings or get_settings()
    validator = validator or TokenValidator(settings.issuer, settings.audience, settings.allowed_algorithms, settings.leeway_seconds, jwks_url=settings.jwks_url)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        pool = None
        if service is None:
            pool = ConnectionPool(f"host={settings.pg_host} port={settings.pg_port} dbname={settings.pg_db} user={settings.pg_user} password={settings.pg_password} connect_timeout=3",
                                  min_size=1, max_size=10, open=False)
            pool.open(wait=False)
            repository, neighbours = RepairRepository(pool), Neighbours(settings)
            app.state.service = RepairService(repository, neighbours, settings)
            app.state.recommendations = RecommendationService(repository, neighbours)
            app.state.repairers = RepairerService(repository, Mailer(settings))
        else:                                   # tests : services fournis par l'appelant
            app.state.service, app.state.recommendations, app.state.repairers = service, recommendations, repairers
        if service is None:
            neighbours.inventory_grpc.start_warmup()     # canal et jeton déjà prêts quand le premier appel arrive (voir InventoryGrpc.start_warmup)
        # surveillance : une pièce certifiée qui devient disponible rapproche d'elle-même les demandes en attente (sans rien réserver)
        stop = asyncio.Event()
        task = asyncio.create_task(auto_match_loop(app.state.service, settings.auto_match_interval_seconds, stop)) \
            if service is None and settings.auto_match_interval_seconds > 0 else None
        yield
        stop.set()
        if service is None:
            neighbours.inventory_grpc.stop_warmup()
        if task:
            await task
        if pool:
            pool.close()

    app = FastAPI(title="ReLoop repairs-service", version="1.0.0", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(CorrelationMetricsMiddleware)
    register_exception_handlers(app)
    require = make_require(validator)
    app.include_router(build_repairs_router(require))
    app.include_router(build_recommendations_router(require))
    app.include_router(build_repairers_router(require))
    app.include_router(health.router)
    return app


def app_factory() -> FastAPI:  # uvicorn --factory app.main:app_factory
    configure_logging()
    return create_app()

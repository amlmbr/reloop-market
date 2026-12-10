"""insights-service : indicateurs et alertes calculés par le pipeline (schéma analytics). Contrat : Backend/contracts/openapi/reloop-api.v1.yaml (tag dashboard).

Règles : aucune valeur n'est inventée (si le pipeline n'a rien produit, `available=false`) ; chaque indicateur porte sa définition,
sa période et sa fraîcheur ; l'identité vient uniquement du jeton Keycloak validé (aucun en-tête X-User n'est lu).
"""
from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from prometheus_client import CollectorRegistry
from psycopg_pool import ConnectionPool

from .core.config import Settings, get_settings
from .core.logging_config import configure_logging
from .core.metrics import PipelineCollector
from .core.middleware import CorrelationMetricsMiddleware
from .exceptions.handlers import register_exception_handlers
from .repositories.alert_repository import AlertRepository
from .repositories.analytics_repository import Repository
from .repositories.report_repository import ReportRepository
from .routers.alerts import build_alerts_router
from .routers.reports import build_reports_router
from .routers.dashboard import build_dashboard_router
from .routers.health import build_health_router
from .security import TokenValidator
from .security.dependencies import make_require


def create_app(settings: Settings | None = None, validator: TokenValidator | None = None, repo: Repository | None = None, alert_repo: AlertRepository | None = None) -> FastAPI:
    settings = settings or get_settings()
    validator = validator or TokenValidator(settings.issuer, settings.audience, settings.allowed_algorithms, settings.leeway_seconds, jwks_url=settings.jwks_url)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        pool = work_pool = None
        app.state.alerts = alert_repo
        if repo is None:
            pool = ConnectionPool(f"host={settings.pg_host} port={settings.pg_port} dbname={settings.pg_db} user={settings.pg_user} password={settings.pg_password} "
                                  "connect_timeout=3 options='-c default_transaction_read_only=on'", min_size=1, max_size=5, open=False)
            pool.open(wait=False)
            app.state.repo = Repository(pool)
            # Centre d'alertes : pool d'ÉCRITURE séparé (traitement humain, abonnements, file) ; sans lui le tableau de bord reste en lecture seule et fonctionne.
            work_pool = ConnectionPool(f"host={settings.pg_host} port={settings.pg_port} dbname={settings.pg_db} user={settings.pg_user} password={settings.pg_password} connect_timeout=3",
                                       min_size=1, max_size=4, open=False)
            work_pool.open(wait=False)
            app.state.alerts = AlertRepository(work_pool)
            app.state.reports = ReportRepository(work_pool)      # rapports hebdomadaires : lecture + enregistrement des demandes de relance
        else:
            app.state.repo = repo
        pipeline_registry.register(PipelineCollector(app.state.repo))
        yield
        if pool:
            pool.close()
        if work_pool:
            work_pool.close()

    pipeline_registry = CollectorRegistry()  # un registre par application : pas de doublon quand les tests créent plusieurs applications
    app = FastAPI(title="ReLoop insights-service", version="1.0.0", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(CorrelationMetricsMiddleware)
    app.state.settings = settings
    register_exception_handlers(app)
    app.include_router(build_dashboard_router(make_require(validator)))
    app.include_router(build_alerts_router(make_require(validator)))
    app.include_router(build_reports_router(make_require(validator)))
    app.include_router(build_health_router(pipeline_registry))
    return app


def app_factory() -> FastAPI:  # uvicorn --factory app.main:app_factory
    configure_logging()
    return create_app()

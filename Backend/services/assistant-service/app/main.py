"""assistant-service : façade sécurisée de l'assistant interne (innovations A6 et A9).
Contrat : Backend/contracts/openapi/reloop-api.v1.yaml (tag assistant). L'identité vient UNIQUEMENT du jeton Keycloak validé ; ce service agit avec les droits de l'utilisateur (son jeton est rejoué vers la passerelle)
et n'a aucun compte technique. Aucune clé Azure ne quitte ce service ; aucun texte du modèle n'est une preuve d'autorité."""
from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from psycopg_pool import AsyncConnectionPool

from .clients.gateway import Gateway
from .clients.providers.foundry import FoundryProvider, OpenRouterProvider
from .clients.providers.ollama import OllamaProvider
from .core import metrics as M
from .core.config import Settings, get_settings
from .core.logging_config import configure_logging
from .core.middleware import CorrelationMetricsMiddleware
from .exceptions.handlers import register_exception_handlers
from .repositories.assistant_repository import Repository
from .routers import health
from .routers.assistant import build_assistant_router
from .routers.customer_assistant import build_customer_router
from .routers.proposals import build_proposals_router
from .routers.automations import build_automations_router
from .routers.preferences import build_preferences_router
from .routers.receipts import build_receipts_router
from .routers.reports import build_reports_router
from .security import TokenValidator
from .security.dependencies import make_require
from .services.agent import Agent
from .services.router import ALL_CLASSES, ExtraProvider
from .services.customer_agent import CUSTOMER_PROMPT, customer_pre_hook
from .services.customer_tools import build_customer_registry
from .services import automations as automation_service
from .services.receipt_intent import staff_pre_hook
from .services.docs import Corpus, OllamaEmbedder
from .services.rag_answer import RagWriter
from .services.router import ProviderRouter
from .services.task_runner import TaskRunner
from .services.tools import build_registry


def build_router(settings: Settings, repo: Repository | None = None) -> ProviderRouter:
    azure = FoundryProvider(settings.foundry_endpoint, settings.foundry_deployment, settings.foundry_api_version, settings.foundry_auth, settings.foundry_api_key, settings.foundry_timeout_seconds)
    local = OllamaProvider(settings.ollama_url, settings.local_model, settings.local_timeout_seconds, settings.local_num_ctx, max_tokens=settings.local_max_tokens)

    async def on_failover(conv, kind, cause):
        M.FAILOVERS.labels(cause).inc()
        if repo:
            await repo.log_provider_event(conv, None, "azure", "local", cause)
    async def on_call(rec):
        M.PROVIDER_CALLS.labels(rec["provider"], rec["outcome"]).inc()
        M.PROVIDER_LATENCY.labels(rec["provider"]).observe((rec.get("latency_ms") or 0) / 1000)
        if rec.get("tokens_in") is not None:
            M.TOKENS.labels(rec["provider"], "in").inc(rec["tokens_in"])
            M.TOKENS.labels(rec["provider"], "out").inc(rec.get("tokens_out") or 0)
        if rec.get("cached_tokens"):
            M.TOKENS.labels(rec["provider"], "cached").inc(rec["cached_tokens"])
        if repo:
            await repo.log_provider_call(rec)

    azure2 = FoundryProvider(settings.foundry2_endpoint, settings.foundry2_deployment, settings.foundry2_api_version, settings.foundry2_auth, settings.foundry2_api_key, settings.foundry_timeout_seconds, name="azure2")
    openrouter = OpenRouterProvider(settings.openrouter_url, settings.openrouter_model, settings.openrouter_api_key, settings.foundry_timeout_seconds)
    classes = frozenset(c.strip() for c in settings.openrouter_data_classes.split(",") if c.strip() in ALL_CLASSES) or frozenset({"public"})
    extras = [ExtraProvider("azure2", azure2, daily_token_cap=settings.foundry2_daily_token_cap, price_in_per_1k=settings.price_in_per_1k_eur, price_out_per_1k=settings.price_out_per_1k_eur),
              ExtraProvider("openrouter", openrouter, allowed_classes=classes, daily_token_cap=settings.openrouter_daily_token_cap)]
    return ProviderRouter(mode=settings.provider_mode, azure=azure, local=local, extras=extras, on_call=on_call, retry=settings.azure_retry, retry_after_budget=settings.azure_retry_after_budget_seconds,
                          breaker_failures=settings.breaker_failures, breaker_open_seconds=settings.breaker_open_seconds, local_start_timeout=settings.local_start_timeout_seconds, on_failover=on_failover)


def create_app(settings: Settings | None = None, validator: TokenValidator | None = None, repo: Any = None, router: ProviderRouter | None = None,
               corpus: Corpus | None = None, gateway: Gateway | None = None) -> FastAPI:
    settings = settings or get_settings()
    validator = validator or TokenValidator(settings.issuer, settings.audience, settings.allowed_algorithms, settings.leeway_seconds, jwks_url=settings.jwks_url)
    embedder = OllamaEmbedder(settings.ollama_url, settings.embedding_model) if settings.embedding_model else None
    corpus = corpus or Corpus(Path(__file__).resolve().parent.parent / "corpus", embedder, settings.embedding_min_similarity)
    registry = build_registry()
    customer_registry = build_customer_registry()
    runner = TaskRunner(settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        pool = None
        if repo is None:
            pool = AsyncConnectionPool(f"host={settings.pg_host} port={settings.pg_port} dbname={settings.pg_db} user={settings.pg_user} password={settings.pg_password} connect_timeout=3",
                                       min_size=1, max_size=10, open=False)
            await pool.open(wait=False)
            app.state.repo = Repository(pool)
        else:
            app.state.repo = repo
        app.state.router = router or build_router(settings, app.state.repo)
        app.state.agent = Agent(router=app.state.router, registry=registry, repo=app.state.repo, corpus=corpus, gateway=gateway or Gateway(settings.gateway_url, settings.tool_timeout_seconds), settings=settings, pre_hook=staff_pre_hook)
        app.state.customer_agent = Agent(router=app.state.router, registry=customer_registry, repo=app.state.repo, corpus=corpus, gateway=app.state.agent.gateway, settings=settings,
                                         system_prompt=CUSTOMER_PROMPT, pre_hook=customer_pre_hook, audience="customer")     # profil CLIENT : registre, consigne et règles distincts
        if settings.rag_model:
            app.state.agent.writer = app.state.customer_agent.writer = RagWriter(settings.ollama_url, settings.rag_model)
        app.state.identity = automation_service.ServiceIdentity(settings)
        bg: list[asyncio.Task] = []
        if repo is None:
            try:
                n = await app.state.repo.fail_stale_tasks(settings.task_stale_seconds)
                p = await app.state.repo.purge_older_than(settings.retention_days)
                logging.getLogger("reloop.assistant").info("démarrage : %s tâche(s) sans signe de vie marquée(s) interrompues, %s conversation(s) purgée(s) (rétention %s j)", n, p, settings.retention_days)
            except Exception as e:  # noqa: BLE001 : la base peut ne pas être prête ; /health/ready le dira
                logging.getLogger("reloop.assistant").warning("nettoyage de démarrage impossible : %s", e)
            bg.append(asyncio.create_task(runner.watch(app.state.repo, settings.task_heartbeat_seconds, settings.task_stale_seconds)))
            local = app.state.router.local
            if hasattr(local, "probe") and settings.provider_mode != "azure":
                bg.append(asyncio.create_task(local.probe()))            # test de capacités réel du modèle local, en tâche de fond (chargement à froid : plus d'une minute)
            bg.append(asyncio.create_task(automation_service.scheduler(app)))     # ne tourne que si l'identité de service est configurée
        yield
        for t in bg:
            t.cancel()
        await runner.stop(app.state.repo)
        if pool:
            await pool.close()

    app = FastAPI(title="ReLoop assistant-service", version="1.0.0", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.settings, app.state.corpus, app.state.registry, app.state.runner = settings, corpus, registry, runner
    app.state.customer_registry = customer_registry
    app.add_middleware(CorrelationMetricsMiddleware)
    register_exception_handlers(app)
    require = make_require(validator)
    app.include_router(build_assistant_router(require))
    app.include_router(build_customer_router(require))
    app.include_router(build_proposals_router(require))
    app.include_router(build_reports_router(require))
    app.include_router(build_receipts_router(require))
    app.include_router(build_automations_router(require))
    app.include_router(build_preferences_router(require))
    app.include_router(health.router)
    return app


def app_factory() -> FastAPI:
    configure_logging()
    return create_app()

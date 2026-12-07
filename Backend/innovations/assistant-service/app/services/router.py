"""Routeur de fournisseurs : Azure/Foundry en principal, Llama local (Ollama) en secours. La bascule est APPLICATIVE (ce service) : un endpoint Azure ne peut pas relancer une machine locale.

États exposés : AZURE_READY (après un appel réussi), AZURE_UNVERIFIED (configuré, jamais vérifié), AZURE_DEGRADED, LOCAL_STARTING, LOCAL_READY, UNAVAILABLE (+ « Azure non configuré » : alors le local est le seul chemin, et c'est affiché).
Politique (docs/innovations/commun/ROUTAGE_AZURE_LLAMA.md) :
  - timeout, réseau, 5xx : nouvelle tentative bornée, puis local s'il est prêt ;
  - 429 : on respecte Retry-After dans un budget de délai, puis local ;
  - 401/403, refus de sécurité : PAS de bascule (le modèle local ne doit pas contourner un refus) ;
  - configuration Azure absente : on l'affiche et on ne la déclare jamais opérationnelle ;
  - disjoncteur : après N échecs, Azure est laissé de côté ; une SONDE de récupération a lieu à une frontière de requête, jamais au milieu d'une réponse.
Chaque bascule est enregistrée (fournisseur d'origine, cause, date). Le routeur ne rejoue aucune action : les outils sont exécutés par l'agent, qui garde un registre par tâche.
"""
from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable

from ..clients.providers.base import AllProvidersUnavailable, ChatResult, Health, Provider, ProviderNotConfigured, ProviderRefused, ProviderUnavailable

log = logging.getLogger("reloop.assistant.router")


ALL_CLASSES = frozenset({"public", "internal", "personal"})


@dataclass
class RouteInfo:
    provider: str
    model: str
    attempts: list[dict[str, Any]] = field(default_factory=list)
    failed_over: bool = False
    cause: str | None = None
    data_class: str = "internal"
    usage: dict[str, int | None] | None = None

    def public(self) -> dict[str, Any]:
        return {"provider": self.provider, "model": self.model, "failed_over": self.failed_over, "cause": self.cause, "attempts": self.attempts, "data_class": self.data_class, "usage": self.usage}


@dataclass
class ExtraProvider:
    """Fournisseur supplémentaire (second déploiement Azure, OpenRouter…) : politique de données, plafond de jetons par jour et disjoncteur PROPRES. Un fournisseur n'est jamais « prêt » sans appel réussi,
    et n'est utilisé pour un appel d'outils que si le test réel de ses capacités l'a démontré."""
    name: str
    provider: Provider
    allowed_classes: frozenset[str] = ALL_CLASSES
    daily_token_cap: int = 0                       # 0 = pas de plafond
    price_in_per_1k: float = 0.0
    price_out_per_1k: float = 0.0
    fails: int = 0
    opened_at: float | None = None
    used_day: str = ""
    used_tokens: int = 0

    def budget_left(self, day: str) -> bool:
        if self.used_day != day:
            self.used_day, self.used_tokens = day, 0
        return self.daily_token_cap <= 0 or self.used_tokens < self.daily_token_cap

    def add_usage(self, day: str, usage: dict | None) -> None:
        if self.used_day != day:
            self.used_day, self.used_tokens = day, 0
        if usage:
            self.used_tokens += int(usage.get("in") or 0) + int(usage.get("out") or 0)


class ProviderRouter:
    def __init__(self, *, mode: str, azure: Provider | None, local: Provider, retry: int = 1, retry_after_budget: float = 8.0, breaker_failures: int = 3,
                 breaker_open_seconds: float = 60.0, local_start_timeout: float = 120.0,
                 on_failover: Callable[[str | None, str, str], Awaitable[None]] | None = None,
                 extras: list[ExtraProvider] | None = None, on_call: Callable[[dict[str, Any]], Awaitable[None]] | None = None,
                 clock: Callable[[], float] = time.monotonic, sleep: Callable[[float], Awaitable[None]] = asyncio.sleep):
        self.mode, self.azure, self.local = mode, azure, local
        self.retry, self.retry_after_budget = retry, retry_after_budget
        self.breaker_failures, self.breaker_open_seconds, self.local_start_timeout = breaker_failures, breaker_open_seconds, local_start_timeout
        self.on_failover = on_failover
        self.extras = extras or []
        self.on_call = on_call                       # journal des appels : fournisseur réel, tentative, issue, délai, jetons (jamais de contenu ni de secret)
        self._clock, self._sleep = clock, sleep
        self._fails = 0
        self._opened_at: float | None = None
        self._local_lock = asyncio.Lock()           # un seul démarrage / test de disponibilité à la fois (pas de tempête)
        self._local_starting = False
        self._last_local_ok: bool | None = None
        self.last_cause: str | None = None

    def preferred_name(self, data_class: str = "internal") -> str:
        """Nom du fournisseur qui répondrait en premier maintenant (sans appel réseau) : sert à isoler le cache de réponses par fournisseur (aucun cache partagé entre fournisseurs)."""
        if self.mode == "local":
            return "local"
        if self.azure is not None and not self.breaker_open and getattr(self.azure, "config_problem", lambda: "x")() is None:
            return "azure"
        if self.mode != "azure":
            for e in self.extras:
                if data_class in e.allowed_classes and not self._extra_open(e) and getattr(e.provider, "config_problem", lambda: "x")() is None:
                    return e.name
        return "local"

    # ---- état ------------------------------------------------------------------------------------------------------------------------
    @property
    def breaker_open(self) -> bool:
        return self._opened_at is not None and (self._clock() - self._opened_at) < self.breaker_open_seconds

    def _half_open(self) -> bool:
        return self._opened_at is not None and not self.breaker_open

    async def state(self) -> dict[str, Any]:
        az = await self.azure.health() if self.azure else Health(False, False, "NOT_CONFIGURED", "aucun adaptateur Azure")
        lo = await self.local.health()
        if self._local_starting:
            s = "LOCAL_STARTING"
        elif self.azure and az.configured and not self.breaker_open and az.state != "NOT_CONFIGURED":
            s = "AZURE_READY" if az.ready else "AZURE_UNVERIFIED"
            if self._fails:
                s = "AZURE_DEGRADED"
        elif self.azure and az.configured and self.breaker_open:
            s = "AZURE_DEGRADED"
        elif lo.ready:
            s = "LOCAL_READY"
        else:
            s = "UNAVAILABLE"
        if s == "AZURE_DEGRADED" and not lo.ready:
            s = "AZURE_DEGRADED"
        return {"state": s, "mode": self.mode, "breaker_open": self.breaker_open, "consecutive_failures": self._fails, "last_failover_cause": self.last_cause,
                "azure": {"configured": az.configured, "state": az.state, "detail": az.detail},
                "local": {"ready": lo.ready, "state": lo.state, "detail": lo.detail, "capabilities": lo.capabilities},
                "extras": [await self._extra_state(e) for e in self.extras]}

    async def _extra_state(self, e: ExtraProvider) -> dict[str, Any]:
        h = await e.provider.health()
        day = time.strftime("%Y-%m-%d", time.gmtime())
        return {"name": e.name, "configured": h.configured, "state": h.state, "detail": h.detail, "ready": h.ready, "capabilities": h.capabilities or getattr(e.provider, "capabilities", {}),
                "allowed_data_classes": sorted(e.allowed_classes), "breaker_open": self._extra_open(e), "tokens_today": e.used_tokens if e.used_day == day else 0, "daily_token_cap": e.daily_token_cap or None}

    def _extra_open(self, e: ExtraProvider) -> bool:
        return e.opened_at is not None and (self._clock() - e.opened_at) < self.breaker_open_seconds

    # ---- disjoncteur -----------------------------------------------------------------------------------------------------------
    def _record_azure_failure(self) -> None:
        self._fails += 1
        if self._fails >= self.breaker_failures:
            self._opened_at = self._clock()

    def _record_azure_success(self) -> None:
        self._fails, self._opened_at = 0, None

    # ---- journal ------------------------------------------------------------------------------------------------------------------
    async def _call(self, prov: Provider, name: str, messages, tools, ctx: dict[str, Any], attempt: int, purpose: str = "chat") -> ChatResult:
        """UN appel au fournisseur, chronométré et journalisé (issue, délai, jetons rapportés). Les exceptions typées sont relancées telles quelles."""
        t0 = self._clock() if False else time.monotonic()
        rec: dict[str, Any] = {"provider": name, "attempt": attempt, "purpose": purpose, "task_id": ctx.get("task_id"), "conversation_id": ctx.get("conversation_id"), "correlation_id": ctx.get("correlation_id")}
        try:
            res = await prov.chat(messages, tools)
        except ProviderRefused as e:
            rec.update(outcome="refused", reason=e.kind)
            raise
        except ProviderNotConfigured as e:
            rec.update(outcome="not_configured", reason=str(e)[:200])
            raise
        except ProviderUnavailable as e:
            rec.update(outcome=e.kind, reason=(e.detail or e.kind)[:200])
            raise
        else:
            u = res.usage or {}
            rec.update(outcome="ok", model=res.model, tokens_in=u.get("in"), tokens_out=u.get("out"), cached_tokens=u.get("cached"), truncated=res.truncated)
            return res
        finally:
            rec["latency_ms"] = int((time.monotonic() - t0) * 1000)
            if self.on_call:
                try:
                    await self.on_call(rec)
                except Exception:  # noqa: BLE001 : le journal ne doit jamais faire échouer un appel
                    log.warning("journal des appels indisponible")

    # ---- fournisseurs supplémentaires -------------------------------------------------------------------------------------------
    async def _try_extras(self, messages, tools, data_class: str, causes: list[str], attempts: list[dict[str, Any]], ctx: dict[str, Any]) -> tuple[ChatResult, ExtraProvider] | None:
        """Essaie, dans l'ordre configuré, les fournisseurs supplémentaires ADMISSIBLES : politique de données, configuration, disjoncteur, plafond de jetons, capacité d'appel d'outils TESTÉE.
        Un refus (401/403/filtre) n'est jamais contourné ; une indisponibilité passe au suivant. Retourne None si aucun n'a répondu."""
        day = time.strftime("%Y-%m-%d", time.gmtime())
        for e in self.extras:
            def skip(why: str, outcome: str) -> None:
                attempts.append({"provider": e.name, "outcome": outcome, "reason": why})
                causes.append(f"{e.name} : {why}")
            if data_class not in e.allowed_classes:
                skip(f"politique de données : les données « {data_class} » ne peuvent pas être envoyées à ce fournisseur", "policy_denied")
                continue
            h = await e.provider.health()
            if not h.configured:
                skip(h.detail or "non configuré", "not_configured")
                continue
            if self._extra_open(e):
                skip("disjoncteur ouvert", "breaker_open")
                continue
            if not e.budget_left(day):
                skip(f"plafond de {e.daily_token_cap} jetons par jour atteint", "budget_exhausted")
                continue
            if tools and (h.capabilities or getattr(e.provider, "capabilities", {})).get("tool_calling") is not True:
                skip("capacité d'appel d'outils non démontrée par un test réel (lancer la sonde)", "capability_untested")
                continue
            try:
                res = await self._call(e.provider, e.name, messages, tools, ctx, 1)
            except ProviderRefused:
                attempts.append({"provider": e.name, "outcome": "refused"})
                raise                                  # aucun contournement d'un refus en changeant de fournisseur
            except ProviderNotConfigured as ex:
                skip(str(ex), "not_configured")
                continue
            except ProviderUnavailable as ex:
                e.fails += 1
                if e.fails >= self.breaker_failures:
                    e.opened_at = self._clock()
                skip(ex.kind, ex.kind)
                continue
            e.fails, e.opened_at = 0, None
            e.add_usage(day, res.usage)
            attempts.append({"provider": e.name, "outcome": "ok"})
            return res, e
        return None

    # ---- local -------------------------------------------------------------------------------------------------------------------
    async def _ensure_local(self) -> None:
        """Vérifie (avec verrou et délai borné) que le runtime local répond et que le modèle installé est présent."""
        async with self._local_lock:
            h = await self.local.health()
            if h.ready:
                self._local_starting = False
                return
            if h.state == "MODEL_MISSING":
                raise ProviderUnavailable("local_unavailable", h.detail)
            # Runtime injoignable : on attend un court délai borné qu'il réponde (démarrage supervisé hors conteneur), sans télécharger de modèle.
            self._local_starting = True
            deadline = self._clock() + min(self.local_start_timeout, 15.0)
            try:
                while self._clock() < deadline:
                    await self._sleep(1.0)
                    if (await self.local.health()).ready:
                        return
                raise ProviderUnavailable("local_unavailable", h.detail or "runtime local injoignable")
            finally:
                self._local_starting = False

    async def _local_chat(self, messages, tools, causes: list[str], attempts: list[dict[str, str]], ctx: dict[str, Any] | None = None) -> ChatResult:
        try:
            await self._ensure_local()
            res = await self._call(self.local, "local", messages, tools, ctx or {}, 1)
            attempts.append({"provider": "local", "outcome": "ok"})
            return res
        except ProviderNotConfigured as e:
            attempts.append({"provider": "local", "outcome": "not_configured"})
            causes.append(f"local : {e}")
        except ProviderUnavailable as e:
            attempts.append({"provider": "local", "outcome": e.kind})
            causes.append(f"local : {e.detail or e.kind}")
        raise AllProvidersUnavailable(causes)

    # ---- appel principal -------------------------------------------------------------------------------------------------------
    async def chat(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]], *, ctx: dict[str, Any] | None = None, stay_local: str | None = None,
                   data_class: str = "internal") -> tuple[ChatResult, RouteInfo]:
        """`stay_local` = cause d'une bascule déjà faite DANS CETTE TÂCHE : les tours suivants restent sur le local (pas d'aller-retour Azure/local en pleine tâche, pas de nouveau délai)."""
        attempts: list[dict[str, str]] = []
        causes: list[str] = []
        ctx = ctx or {}
        info_kw = {"data_class": data_class}

        if stay_local and self.mode != "azure":
            causes.append(f"azure : {stay_local}")
            attempts.append({"provider": "azure", "outcome": "skipped_after_failover"})
            res = await self._local_chat(messages, tools, causes, attempts, ctx)
            return res, RouteInfo(res.provider, res.model, attempts, failed_over=True, cause=stay_local, usage=res.usage, **info_kw)

        if self.mode == "local":
            res = await self._local_chat(messages, tools, causes, attempts, ctx)
            return res, RouteInfo(res.provider, res.model, attempts, usage=res.usage, **info_kw)

        az_h = await self.azure.health() if self.azure else Health(False, False, "NOT_CONFIGURED")
        azure_usable = bool(self.azure) and az_h.configured and not self.breaker_open
        if not azure_usable:
            if self.mode == "azure":
                raise AllProvidersUnavailable([f"azure : {az_h.detail or 'disjoncteur ouvert'}"])
            causes.append(f"azure : {az_h.detail}" if not az_h.configured else "azure : disjoncteur ouvert")
            attempts.append({"provider": "azure", "outcome": "not_configured" if not az_h.configured else "breaker_open"})
            ex = await self._try_extras(messages, tools, data_class, causes, attempts, ctx)
            if ex:
                res, ent = ex
                return res, RouteInfo(res.provider, res.model, attempts, failed_over=True, cause=causes[0], usage=res.usage, **info_kw)
            res = await self._local_chat(messages, tools, causes, attempts, ctx)
            return res, RouteInfo(res.provider, res.model, attempts, failed_over=az_h.configured, cause=causes[0] if az_h.configured else None, usage=res.usage, **info_kw)

        probe = self._half_open()       # sonde de récupération : un seul essai, à cette frontière de requête
        tries = 1 if probe else 1 + self.retry
        cause = ""
        for i in range(tries):
            try:
                res = await self._call(self.azure, "azure", messages, tools, ctx, i + 1)
                self._record_azure_success()
                attempts.append({"provider": "azure", "outcome": "ok"})
                return res, RouteInfo(res.provider, res.model, attempts, usage=res.usage, **info_kw)
            except ProviderRefused:
                attempts.append({"provider": "azure", "outcome": "refused"})
                raise                                   # PAS de contournement par le modèle local
            except ProviderNotConfigured as e:
                attempts.append({"provider": "azure", "outcome": "not_configured"})
                cause = f"configuration : {e}"
                break
            except ProviderUnavailable as e:
                attempts.append({"provider": "azure", "outcome": e.kind})
                cause = e.kind
                if e.kind == "rate_limited":
                    wait = e.retry_after if e.retry_after is not None else 1.0
                    if wait <= self.retry_after_budget and i + 1 < tries:
                        await self._sleep(wait)
                        continue
                    break                               # attente trop longue pour notre budget : on bascule
                if i + 1 < tries:
                    await self._sleep(0.5)
        self._record_azure_failure()
        if self.mode == "azure":
            raise AllProvidersUnavailable([f"azure : {cause}"])
        self.last_cause = cause
        causes.append(f"azure : {cause}")
        ex = await self._try_extras(messages, tools, data_class, causes, attempts, ctx)
        if ex:
            res, ent = ex
            if self.on_failover:
                await self.on_failover(ctx.get("conversation_id"), f"azure->{ent.name}", cause)
            return res, RouteInfo(res.provider, res.model, attempts, failed_over=True, cause=cause, usage=res.usage, **info_kw)
        if self.on_failover:
            await self.on_failover(ctx.get("conversation_id"), "azure->local", cause)
        res = await self._local_chat(messages, tools, causes, attempts, ctx)
        return res, RouteInfo(res.provider, res.model, attempts, failed_over=True, cause=cause, usage=res.usage, **info_kw)

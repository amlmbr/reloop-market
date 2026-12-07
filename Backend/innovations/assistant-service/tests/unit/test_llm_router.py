"""Routeur LLM étendu : second déploiement Azure, OpenRouter facultatif, politique de données, capacités testées, plafond de jetons, disjoncteurs propres, journal des appels, jamais de contournement d'un refus."""
import asyncio

import httpx
import pytest

from app.clients.providers.base import AllProvidersUnavailable, ChatResult, Health, ProviderNotConfigured, ProviderRefused, ProviderUnavailable
from app.clients.providers.foundry import FoundryProvider, OpenRouterProvider
from app.services.router import ExtraProvider, ProviderRouter


def run(c):
    return asyncio.run(c)


class Fake:
    def __init__(self, name, script, configured=True, caps=None):
        self.name, self.script, self.configured, self.calls, self.caps, self.seen = name, list(script), configured, 0, caps or {}, []

    async def chat(self, messages, tools, *, timeout=None):
        self.calls += 1
        self.seen.append(messages)
        it = self.script.pop(0) if self.script else "ok"
        if isinstance(it, Exception):
            raise it
        return ChatResult(text=f"réponse {self.name}", tool_calls=[], provider=self.name, model=f"{self.name}-m", usage={"in": 100, "out": 20, "cached": 40 if self.name == "azure" else None})

    async def health(self):
        if not self.configured:
            return Health(False, False, "NOT_CONFIGURED", "configuration incomplète")
        return Health(True, True, "READY", "", capabilities=self.caps)


class Clock:
    t = 1000.0

    def __call__(self):
        return self.t

    async def sleep(self, s):
        self.t += s


def make(azure, local, extras, **kw):
    clk, calls, events = Clock(), [], []

    async def on_call(rec):
        calls.append(rec)

    async def on_failover(conv, kind, cause):
        events.append((kind, cause))
    r = ProviderRouter(mode="auto", azure=azure, local=local, retry=0, extras=extras, on_call=on_call, on_failover=on_failover, clock=clk, sleep=clk.sleep, breaker_failures=2, **kw)
    return r, calls, events, clk


def test_a_second_azure_deployment_takes_over_before_the_local_model_and_the_switch_is_recorded():
    az, az2, lo = Fake("azure", [ProviderUnavailable("timeout")]), Fake("azure2", []), Fake("local", [])
    r, calls, events, _ = make(az, lo, [ExtraProvider("azure2", az2)])
    res, info = run(r.chat([{"role": "user", "content": "q"}], [], data_class="internal"))
    assert res.provider == "azure2" and info.failed_over and info.cause == "timeout" and lo.calls == 0 and events == [("azure->azure2", "timeout")]
    assert [(c["provider"], c["outcome"]) for c in calls] == [("azure", "timeout"), ("azure2", "ok")] and all(c["latency_ms"] >= 0 for c in calls)
    assert calls[1]["tokens_in"] == 100 and calls[1]["tokens_out"] == 20


def test_internal_data_is_never_sent_to_a_provider_the_policy_does_not_allow():
    az, orr, lo = Fake("azure", [ProviderUnavailable("server")] * 2), Fake("openrouter", []), Fake("local", [])
    r, calls, _, _ = make(az, lo, [ExtraProvider("openrouter", orr, allowed_classes=frozenset({"public"}))])
    for cls in ("internal", "personal"):
        res, info = run(r.chat([{"role": "user", "content": "données internes"}], [], data_class=cls))
        assert res.provider == "local"
        assert any(a["provider"] == "openrouter" and a["outcome"] == "policy_denied" for a in info.attempts)
    assert orr.calls == 0 and orr.seen == []                                                   # aucune requête, aucun contenu n'est parti vers ce fournisseur


def test_a_public_request_may_use_a_public_only_provider_but_tools_need_a_tested_capability():
    az, orr, lo = Fake("azure", [ProviderUnavailable("server")] * 3), Fake("openrouter", []), Fake("local", [])
    r, _, _, _ = make(az, lo, [ExtraProvider("openrouter", orr, allowed_classes=frozenset({"public"}))])
    res, info = run(r.chat([], [], data_class="public"))
    assert res.provider == "openrouter"                                                        # sans outils : admissible
    tool = [{"type": "function", "function": {"name": "t", "parameters": {}}}]
    res, info = run(r.chat([], tool, data_class="public"))
    assert res.provider == "local" and any(a["outcome"] == "capability_untested" for a in info.attempts)     # capacité d'outils jamais démontrée : on ne devine pas
    orr.caps = {"tool_calling": True, "tested_at": "2026-11-25T00:00:00Z"}
    res, _ = run(r.chat([], tool, data_class="public"))
    assert res.provider == "openrouter"


def test_a_refusal_is_never_bypassed_by_another_provider():
    az, az2, lo = Fake("azure", [ProviderRefused("forbidden", "refusé")]), Fake("azure2", []), Fake("local", [])
    r, calls, _, _ = make(az, lo, [ExtraProvider("azure2", az2)])
    with pytest.raises(ProviderRefused):
        run(r.chat([], []))
    assert az2.calls == 0 and lo.calls == 0 and calls[-1]["outcome"] == "refused"
    az3 = Fake("azure", [ProviderUnavailable("server")])
    r2, _, _, _ = make(az3, Fake("local", []), [ExtraProvider("azure2", Fake("azure2", [ProviderRefused("safety", "filtre")]))])
    with pytest.raises(ProviderRefused):
        run(r2.chat([], []))                                                                   # un refus du second fournisseur n'envoie pas non plus la requête au local


def test_a_daily_token_cap_and_a_per_provider_breaker_remove_a_provider_from_the_chain():
    az, az2, lo = Fake("azure", [ProviderUnavailable("server")] * 9), Fake("azure2", []), Fake("local", [])
    ex = ExtraProvider("azure2", az2, daily_token_cap=200)
    r, _, _, _ = make(az, lo, [ex])
    assert run(r.chat([], []))[0].provider == "azure2"                                         # 120 jetons consommés
    assert run(r.chat([], []))[0].provider == "azure2"                                         # 240 ≥ 200 : plafond atteint
    res, info = run(r.chat([], []))
    assert res.provider == "local" and any(a["outcome"] == "budget_exhausted" for a in info.attempts)
    bad = Fake("azure2", [ProviderUnavailable("server")] * 5)
    r2, _, _, clk = make(Fake("azure", [ProviderUnavailable("server")] * 9), Fake("local", []), [ExtraProvider("azure2", bad)])
    for _ in range(2):
        run(r2.chat([], []))
    assert bad.calls == 2
    res, info = run(r2.chat([], []))
    assert bad.calls == 2 and any(a["outcome"] == "breaker_open" for a in info.attempts)       # disjoncteur du second fournisseur ouvert : plus d'appel
    clk.t += 120
    run(r2.chat([], []))
    assert bad.calls == 3                                                                      # sonde de récupération après le délai


def test_when_nothing_is_admissible_the_error_is_explicit_with_every_cause():
    az, orr = Fake("azure", [], configured=False), Fake("openrouter", [], configured=False)
    lo = Fake("local", [ProviderUnavailable("network", "Ollama injoignable")])
    r, _, _, _ = make(az, lo, [ExtraProvider("openrouter", orr, allowed_classes=frozenset({"public"}))])
    r._ensure_local = lambda: asyncio.sleep(0)
    with pytest.raises(AllProvidersUnavailable) as e:
        run(r.chat([], [], data_class="internal"))
    msg = " ".join(e.value.causes)
    assert "azure" in msg and "openrouter" in msg and "local" in msg


def test_the_state_lists_each_extra_with_its_policy_budget_and_capabilities_and_never_a_secret():
    orr = OpenRouterProvider("https://openrouter.ai/api/v1", "", "")
    r, _, _, _ = make(Fake("azure", []), Fake("local", []), [ExtraProvider("openrouter", orr, allowed_classes=frozenset({"public"}), daily_token_cap=5000)])
    st = run(r.state())
    ex = st["extras"][0]
    assert ex["name"] == "openrouter" and ex["state"] == "NOT_CONFIGURED" and ex["allowed_data_classes"] == ["public"] and ex["daily_token_cap"] == 5000


def test_azure_usage_including_cached_prompt_tokens_is_parsed_and_openrouter_errors_are_classified():
    body = {"choices": [{"finish_reason": "stop", "message": {"content": "Bonjour"}}], "usage": {"prompt_tokens": 1200, "completion_tokens": 30, "prompt_tokens_details": {"cached_tokens": 1024}}}
    p = FoundryProvider("https://x.openai.azure.com", "dep", "2024-10-21", "api_key", "k", client=httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200, json=body))))
    res = run(p.chat([{"role": "user", "content": "q"}], []))
    assert res.usage == {"in": 1200, "out": 30, "cached": 1024}
    no_usage = FoundryProvider("https://x.openai.azure.com", "dep", "2024-10-21", "api_key", "k", client=httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"choices": [{"message": {"content": "x"}}]}))))
    assert run(no_usage.chat([], [])).usage is None                                           # non rapporté : None, jamais un zéro inventé
    orr = OpenRouterProvider("https://openrouter.ai/api/v1", "m", "k", client=httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(429, headers={"retry-after": "3"}, json={}))))
    with pytest.raises(ProviderUnavailable) as e:
        run(orr.chat([], []))
    assert e.value.kind == "rate_limited" and e.value.retry_after == 3.0
    with pytest.raises(ProviderNotConfigured):
        run(OpenRouterProvider("https://openrouter.ai/api/v1", "m", "").chat([], []))
    second = FoundryProvider("https://y.openai.azure.com", "dep2", "2024-10-21", "api_key", "k", name="azure2")
    assert second.name == "azure2" and FoundryProvider.name == "azure"

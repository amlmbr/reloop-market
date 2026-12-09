"""Routeur Azure / local : la politique de bascule est testée avec des doubles contrôlés du transport (aucune panne réelle provoquée, aucune facture)."""
import asyncio

import pytest

from app.clients.providers.base import AllProvidersUnavailable, ChatResult, Health, ProviderNotConfigured, ProviderRefused, ProviderUnavailable
from app.services.router import ProviderRouter


class Fake:
    def __init__(self, name, outcomes, configured=True, model="m", health_ready=True):
        self.name, self.outcomes, self.calls, self.configured, self.model, self.health_ready = name, list(outcomes), 0, configured, model, health_ready

    async def chat(self, messages, tools, *, timeout=None):
        self.calls += 1
        o = self.outcomes.pop(0) if self.outcomes else "ok"
        if isinstance(o, Exception):
            raise o
        return ChatResult(text=f"réponse {self.name}", tool_calls=[], provider=self.name, model=self.model)

    async def health(self):
        if not self.configured:
            return Health(False, False, "NOT_CONFIGURED", "non configuré")
        return Health(True, self.health_ready, "READY" if self.health_ready else "UNREACHABLE", "")


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t

    async def sleep(self, s):
        self.t += s


def router(azure, local, **kw):
    clk = Clock()
    events = []

    async def on_failover(conv, kind, cause):
        events.append((kind, cause))
    r = ProviderRouter(mode=kw.pop("mode", "auto"), azure=azure, local=local, on_failover=on_failover, clock=clk, sleep=clk.sleep, **kw)
    return r, clk, events


def run(coro):
    return asyncio.run(coro)


def test_azure_answers_when_healthy_and_local_is_not_called():
    az, lo = Fake("azure", ["ok"]), Fake("local", [])
    r, _, ev = router(az, lo)
    res, info = run(r.chat([], []))
    assert res.provider == "azure" and not info.failed_over and lo.calls == 0 and ev == []


def test_timeout_is_retried_then_falls_back_to_local_and_the_cause_is_recorded():
    az, lo = Fake("azure", [ProviderUnavailable("timeout"), ProviderUnavailable("timeout")]), Fake("local", ["ok"])
    r, _, ev = router(az, lo, retry=1)
    res, info = run(r.chat([], [], ctx={"conversation_id": "c1"}))
    assert (res.provider, info.failed_over, info.cause) == ("local", True, "timeout")
    assert az.calls == 2 and lo.calls == 1 and ev == [("azure->local", "timeout")]


def test_rate_limit_waits_retry_after_within_budget_then_succeeds_on_azure():
    az, lo = Fake("azure", [ProviderUnavailable("rate_limited", retry_after=2.0), "ok"]), Fake("local", [])
    r, clk, _ = router(az, lo, retry=1, retry_after_budget=8.0)
    res, info = run(r.chat([], []))
    assert res.provider == "azure" and clk.t == 1002.0 and lo.calls == 0


def test_rate_limit_longer_than_the_budget_falls_back_without_waiting():
    az, lo = Fake("azure", [ProviderUnavailable("rate_limited", retry_after=60.0)]), Fake("local", ["ok"])
    r, clk, _ = router(az, lo, retry_after_budget=8.0)
    res, info = run(r.chat([], []))
    assert res.provider == "local" and info.cause == "rate_limited" and clk.t == 1000.0


@pytest.mark.parametrize("kind", ["unauthorized", "forbidden", "safety"])
def test_refusals_never_fall_back_to_the_local_model(kind):
    az, lo = Fake("azure", [ProviderRefused(kind)]), Fake("local", ["ok"])
    r, _, ev = router(az, lo)
    with pytest.raises(ProviderRefused):
        run(r.chat([], []))
    assert lo.calls == 0 and ev == []


def test_azure_not_configured_uses_local_and_says_so():
    az, lo = Fake("azure", [], configured=False), Fake("local", ["ok"])
    r, _, ev = router(az, lo)
    res, info = run(r.chat([], []))
    assert res.provider == "local" and az.calls == 0 and not info.failed_over
    state = run(r.state())
    assert state["state"] == "LOCAL_READY" and state["azure"]["state"] == "NOT_CONFIGURED"


def test_no_azure_adapter_at_all_is_handled():
    r, _, _ = router(None, Fake("local", ["ok"]))
    assert run(r.chat([], []))[0].provider == "local"


def test_both_unavailable_raises_with_every_cause():
    az, lo = Fake("azure", [ProviderUnavailable("server"), ProviderUnavailable("server")]), Fake("local", [ProviderUnavailable("network", "runtime local injoignable")], health_ready=True)
    r, _, _ = router(az, lo)
    with pytest.raises(AllProvidersUnavailable) as e:
        run(r.chat([], []))
    assert any("azure" in c for c in e.value.causes) and any("local" in c for c in e.value.causes)


def test_local_not_installed_is_reported_not_downloaded():
    az, lo = Fake("azure", [ProviderUnavailable("timeout")] * 2), Fake("local", [ProviderNotConfigured("modèle non installé")])
    r, _, _ = router(az, lo)
    with pytest.raises(AllProvidersUnavailable) as e:
        run(r.chat([], []))
    assert any("non installé" in c for c in e.value.causes)


def test_breaker_opens_after_repeated_failures_then_a_probe_recovers_azure():
    az = Fake("azure", [ProviderUnavailable("server")] * 6 + ["ok"])
    lo = Fake("local", ["ok"] * 5)
    r, clk, _ = router(az, lo, retry=1, breaker_failures=3, breaker_open_seconds=60.0)
    for _ in range(3):
        assert run(r.chat([], []))[0].provider == "local"
    assert r.breaker_open
    before = az.calls
    res, info = run(r.chat([], []))                       # disjoncteur ouvert : Azure n'est même pas tenté
    assert res.provider == "local" and az.calls == before
    clk.t += 61                                           # délai écoulé : UNE sonde à la frontière de requête
    az.outcomes = ["ok"]
    res, info = run(r.chat([], []))
    assert res.provider == "azure" and not r.breaker_open and r._fails == 0


def test_failed_probe_reopens_the_breaker_with_a_single_attempt():
    az, lo = Fake("azure", [ProviderUnavailable("server")] * 20), Fake("local", ["ok"] * 10)
    r, clk, _ = router(az, lo, retry=1, breaker_failures=1, breaker_open_seconds=30.0)
    run(r.chat([], []))
    assert r.breaker_open
    clk.t += 31
    n = az.calls
    run(r.chat([], []))
    assert az.calls == n + 1 and r.breaker_open            # une seule tentative de sonde (pas de tempête), puis le local


def test_mode_local_never_calls_azure_and_mode_azure_never_falls_back():
    az, lo = Fake("azure", ["ok"]), Fake("local", ["ok"])
    r, _, _ = router(az, lo, mode="local")
    assert run(r.chat([], []))[0].provider == "local" and az.calls == 0
    az2, lo2 = Fake("azure", [ProviderUnavailable("timeout")] * 2), Fake("local", ["ok"])
    r2, _, _ = router(az2, lo2, mode="azure")
    with pytest.raises(AllProvidersUnavailable):
        run(r2.chat([], []))
    assert lo2.calls == 0


def test_state_reports_unavailable_when_nothing_works():
    r, _, _ = router(Fake("azure", [], configured=False), Fake("local", [], health_ready=False))
    assert run(r.state())["state"] == "UNAVAILABLE"

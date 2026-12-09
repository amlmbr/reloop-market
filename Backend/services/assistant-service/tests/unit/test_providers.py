"""Adaptateurs Foundry (Azure) et Ollama (local) avec transport HTTP SIMULÉ : traduction des messages, classification des erreurs, états de configuration.
Aucun appel réseau réel : ces tests ne prouvent PAS que Azure fonctionne, seulement que l'adaptateur traduit et classe correctement."""
import asyncio
import json

import httpx
import pytest

from app.clients.providers.base import ProviderNotConfigured, ProviderRefused, ProviderUnavailable
from app.clients.providers.foundry import FoundryProvider, _to_openai
from app.clients.providers.ollama import OllamaProvider, _to_ollama


def run(c):
    return asyncio.run(c)


def client(handler):
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def foundry(handler, **kw):
    async def tok():
        return "TOKEN-ENTRA", 9999999999.0
    base = dict(endpoint="https://x.example", deployment="dep", api_version="2024-10-21", auth="entra", client=client(handler), token_getter=tok)
    base.update(kw)
    return FoundryProvider(**base)


HIST = [{"role": "system", "content": "s"}, {"role": "user", "content": "q"},
        {"role": "assistant", "content": "", "tool_calls": [{"id": "c1", "name": "list_orders", "arguments": {"period": "today"}}]},
        {"role": "tool", "name": "list_orders", "tool_call_id": "c1", "content": "R"}]


# ---- traduction -------------------------------------------------------------------------------------------------------------------------
def test_openai_translation_serializes_arguments_and_keeps_tool_call_ids():
    out = _to_openai(HIST)
    assert out[2]["tool_calls"][0]["function"]["arguments"] == '{"period": "today"}' and out[2]["tool_calls"][0]["id"] == "c1" and out[3]["tool_call_id"] == "c1"


def test_ollama_translation_keeps_arguments_as_objects_and_names_the_tool():
    out = _to_ollama(HIST)
    assert out[2]["tool_calls"][0]["function"]["arguments"] == {"period": "today"} and out[3] == {"role": "tool", "tool_name": "list_orders", "content": "R"}


# ---- Foundry : configuration -------------------------------------------------------------------------------------------------------------
def test_empty_configuration_is_not_configured_never_ready():
    p = FoundryProvider("", "", "", client=client(lambda r: httpx.Response(500)))
    h = run(p.health())
    assert not h.configured and not h.ready and h.state == "NOT_CONFIGURED" and "FOUNDRY_ENDPOINT" in h.detail
    with pytest.raises(ProviderNotConfigured):
        run(p.chat([{"role": "user", "content": "x"}], []))


def test_api_key_mode_requires_a_key_and_unknown_mode_is_rejected():
    assert "api_key" in FoundryProvider("https://x", "d", "v", auth="api_key").config_problem()
    assert FoundryProvider("https://x", "d", "v", auth="api_key", api_key="k").config_problem() is None
    assert "entra ou api_key" in FoundryProvider("https://x", "d", "v", auth="basic", token_getter=lambda: None).config_problem()


def test_configured_but_never_called_is_unverified_not_ready_and_becomes_ready_only_after_a_real_success():
    def ok(req):
        return httpx.Response(200, json={"choices": [{"message": {"content": "bonjour"}, "finish_reason": "stop"}]})
    p = foundry(ok)
    h = run(p.health())
    assert h.configured and not h.ready and h.state == "UNVERIFIED"
    run(p.chat([{"role": "user", "content": "x"}], []))
    h = run(p.health())
    assert h.ready and h.state == "READY"


# ---- Foundry : appel -----------------------------------------------------------------------------------------------------------------------
def test_request_shape_uses_entra_token_never_a_keycloak_token_and_returns_tool_calls():
    seen = {}

    def handler(req):
        seen["url"], seen["auth"], seen["body"] = str(req.url), req.headers.get("authorization"), json.loads(req.content)
        return httpx.Response(200, json={"choices": [{"finish_reason": "tool_calls", "message": {"content": None, "tool_calls": [
            {"id": "t1", "type": "function", "function": {"name": "list_orders", "arguments": "{\"period\": \"today\"}"}}]}}]})
    res = run(foundry(handler).chat(HIST, [{"type": "function", "function": {"name": "list_orders", "parameters": {}}}]))
    assert seen["url"].startswith("https://x.example/openai/deployments/dep/chat/completions") and "api-version=2024-10-21" in seen["url"]
    assert seen["auth"] == "Bearer TOKEN-ENTRA" and seen["body"]["temperature"] == 0 and seen["body"]["tools"]
    assert res.tool_calls[0].name == "list_orders" and res.tool_calls[0].arguments == {"period": "today"} and res.provider == "azure"


def test_api_key_header_is_used_in_api_key_mode():
    seen = {}

    def handler(req):
        seen["h"] = dict(req.headers)
        return httpx.Response(200, json={"choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}]})
    run(foundry(handler, auth="api_key", api_key="CLE-TEST", token_getter=None).chat([{"role": "user", "content": "x"}], []))
    assert seen["h"]["api-key"] == "CLE-TEST" and "authorization" not in seen["h"]


def test_malformed_tool_arguments_become_an_empty_dict_not_a_crash():
    def handler(req):
        return httpx.Response(200, json={"choices": [{"finish_reason": "tool_calls", "message": {"tool_calls": [{"function": {"name": "x", "arguments": "{pas du json"}}]}}]})
    res = run(foundry(handler).chat([{"role": "user", "content": "x"}], []))
    assert res.tool_calls[0].arguments == {} and res.tool_calls[0].id.startswith("call_")


@pytest.mark.parametrize("status,headers,body,exc,kind", [
    (429, {"retry-after": "3"}, {}, ProviderUnavailable, "rate_limited"),
    (500, {}, {}, ProviderUnavailable, "server"),
    (503, {}, {}, ProviderUnavailable, "server"),
    (401, {}, {}, ProviderRefused, "unauthorized"),
    (403, {}, {}, ProviderRefused, "forbidden"),
    (400, {}, {"error": {"code": "content_filter"}}, ProviderRefused, "safety"),
    (400, {}, {"error": {"code": "invalid_request"}}, ProviderUnavailable, "server"),
    (200, {}, {"choices": [{"finish_reason": "content_filter", "message": {"content": ""}}]}, ProviderRefused, "safety"),
])
def test_http_outcomes_are_classified(status, headers, body, exc, kind):
    with pytest.raises(exc) as e:
        run(foundry(lambda req: httpx.Response(status, headers=headers, json=body)).chat([{"role": "user", "content": "x"}], []))
    assert e.value.kind == kind


def test_retry_after_is_carried_for_the_routers_budget():
    with pytest.raises(ProviderUnavailable) as e:
        run(foundry(lambda r: httpx.Response(429, headers={"retry-after": "7"})).chat([{"role": "user", "content": "x"}], []))
    assert e.value.retry_after == 7.0


def test_timeout_and_network_errors_are_unavailable_not_refused():
    def to(req):
        raise httpx.ReadTimeout("t")

    def net(req):
        raise httpx.ConnectError("c")
    with pytest.raises(ProviderUnavailable) as e1:
        run(foundry(to).chat([{"role": "user", "content": "x"}], []))
    with pytest.raises(ProviderUnavailable) as e2:
        run(foundry(net).chat([{"role": "user", "content": "x"}], []))
    assert e1.value.kind == "timeout" and e2.value.kind == "network"


# ---- Ollama ----------------------------------------------------------------------------------------------------------------------------------
def ollama(handler):
    return OllamaProvider("http://ollama:11434", "llama3.2:latest", client=client(handler))


def test_ollama_parses_tool_calls_with_object_or_string_arguments():
    def handler(req):
        assert json.loads(req.content)["stream"] is False
        return httpx.Response(200, json={"message": {"content": "", "tool_calls": [
            {"function": {"name": "list_orders", "arguments": {"period": "today"}}},
            {"function": {"name": "get_inventory", "arguments": "{\"sku\": \"A\"}"}}]}})
    res = run(ollama(handler).chat([{"role": "user", "content": "x"}], []))
    assert [c.arguments for c in res.tool_calls] == [{"period": "today"}, {"sku": "A"}] and res.provider == "local"


def test_ollama_generation_is_bounded_so_a_repetition_loop_cannot_run_until_the_timeout():
    seen = {}

    def handler(req):
        seen.update(json.loads(req.content)["options"])
        return httpx.Response(200, json={"message": {"content": "ok"}})
    run(ollama(handler).chat([{"role": "user", "content": "x"}], []))
    assert seen["temperature"] == 0 and 0 < seen["num_predict"] <= 1000      # constaté : 3 650 jetons en 170 s avant le délai de 180 s (llama3.2 3 B, boucle de répétition)


def test_ollama_reports_truncation_when_the_cap_stops_the_generation():
    cut = run(ollama(lambda req: httpx.Response(200, json={"message": {"content": "début"}, "done_reason": "length"})).chat([{"role": "user", "content": "x"}], []))
    full = run(ollama(lambda req: httpx.Response(200, json={"message": {"content": "fin."}, "done_reason": "stop"})).chat([{"role": "user", "content": "x"}], []))
    assert cut.truncated is True and full.truncated is False


def test_ollama_404_means_model_not_installed_and_5xx_unavailable_and_unreachable_network():
    with pytest.raises(ProviderNotConfigured):
        run(ollama(lambda r: httpx.Response(404)).chat([{"role": "user", "content": "x"}], []))
    with pytest.raises(ProviderUnavailable):
        run(ollama(lambda r: httpx.Response(500)).chat([{"role": "user", "content": "x"}], []))

    def down(req):
        raise httpx.ConnectError("refused")
    with pytest.raises(ProviderUnavailable) as e:
        run(ollama(down).chat([{"role": "user", "content": "x"}], []))
    assert e.value.kind == "network"


def test_ollama_health_states():
    ready = run(ollama(lambda r: httpx.Response(200, json={"models": [{"name": "llama3.2:latest"}]})).health())
    missing = run(ollama(lambda r: httpx.Response(200, json={"models": [{"name": "autre:1b"}]})).health())

    def down(req):
        raise httpx.ConnectError("x")
    unreachable = run(ollama(down).health())
    assert (ready.ready, ready.state) == (True, "READY")
    assert (missing.ready, missing.state) == (False, "MODEL_MISSING") and "autre:1b" in missing.detail
    assert (unreachable.ready, unreachable.state) == (False, "UNREACHABLE")


def test_ollama_capabilities_are_only_known_after_a_real_probe():
    p = ollama(lambda r: httpx.Response(200, json={"message": {"content": "Bonjour", "tool_calls": [{"function": {"name": "get_time", "arguments": {"zone": "Europe/Paris"}}}]}}))
    assert p.capabilities == {}
    out = run(p.probe())
    assert out["french_reply"] and out["tool_calling"] and p.capabilities["tool_calling"] is True and "tested_at" in out


def test_probe_reports_the_error_and_does_not_claim_capabilities_when_the_model_is_missing():
    p = ollama(lambda r: httpx.Response(404))
    out = run(p.probe())
    assert "error" in out and "tool_calling" not in out

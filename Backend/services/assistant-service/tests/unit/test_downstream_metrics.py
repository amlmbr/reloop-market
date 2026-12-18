"""Appels de l'assistant vers les autres services : chaque appel est compté par cible et par issue (ok, refusé, erreur, injoignable), sans identifiant ni contenu."""
import asyncio

import httpx
import pytest

from app.clients.gateway import Gateway
from app.core import metrics as M
from app.exceptions import ToolDenied, ToolError


def count(target: str, outcome: str) -> float:
    return M.DOWNSTREAM_CALLS.labels(target, outcome)._value.get()  # noqa: SLF001 : lecture directe du compteur pour le test


def gateway(handler) -> Gateway:
    return Gateway("http://gateway", client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))


def test_every_outcome_is_counted_by_target():
    answers = {"/v1/orders": httpx.Response(200, json={"items": []}), "/v1/stock": httpx.Response(403), "/v1/catalog": httpx.Response(503)}
    g = gateway(lambda request: answers[request.url.path])
    before = {k: count(*k) for k in (("orders", "ok"), ("stock", "refused"), ("catalog", "error"))}
    asyncio.run(g.request("GET", "/v1/orders", "t"))
    with pytest.raises(ToolDenied):
        asyncio.run(g.request("GET", "/v1/stock", "t"))
    with pytest.raises(ToolError):
        asyncio.run(g.request("GET", "/v1/catalog", "t"))
    assert {k: count(*k) - v for k, v in before.items()} == {("orders", "ok"): 1, ("stock", "refused"): 1, ("catalog", "error"): 1}


def test_an_unreachable_service_is_counted_as_such():
    def down(request):
        raise httpx.ConnectError("refusé")
    before = count("payments", "unreachable")
    with pytest.raises(ToolError):
        asyncio.run(gateway(down).request("GET", "/v1/payments", "t"))
    assert count("payments", "unreachable") == before + 1

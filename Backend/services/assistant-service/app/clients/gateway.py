"""Client HTTP de la passerelle : l'assistant appelle l'API de ReLoop AVEC LE JETON DE L'UTILISATEUR (jamais un compte technique)."""
from __future__ import annotations

from typing import Any

import time

import httpx

from ..core import metrics as M

from dataclasses import dataclass

from ..exceptions import ToolDenied, ToolError, WriteInDoubt


@dataclass
class SendResult:
    status: int
    body: Any
    replay: bool = False          # en-tête Idempotent-Replay du service : la réponse est celle d'une exécution précédente


def _target(path: str) -> str:
    """Service visé, déduit du chemin d'API (catégorie : jamais d'identifiant ni de contenu)."""
    parts = path.strip("/").split("/")
    return parts[1] if len(parts) > 1 and parts[0] == "v1" else (parts[0] or "autre")


def _record(path: str, started: float, outcome: str) -> None:
    target = _target(path)
    M.DOWNSTREAM_CALLS.labels(target, outcome).inc()
    M.DOWNSTREAM_SECONDS.labels(target).observe(time.monotonic() - started)


class Gateway:
    """Client de la passerelle : transmet le jeton de l'utilisateur (jamais loggé), borne les délais et normalise les refus."""

    def __init__(self, base_url: str, timeout: float = 15.0, client: httpx.AsyncClient | None = None):
        self.base_url, self.timeout, self._client = base_url.rstrip("/"), timeout, client

    async def request(self, method: str, path: str, token: str, *, params: dict | None = None, json_body: Any = None) -> Any:
        c = self._client or httpx.AsyncClient()
        started = time.monotonic()
        try:
            r = await c.request(method, self.base_url + path, params=params, json=json_body, headers={"Authorization": f"Bearer {token}", "X-Correlation-Id": "assistant"}, timeout=self.timeout)
        except httpx.HTTPError as e:
            _record(path, started, "unreachable")
            raise ToolError(f"API injoignable ({type(e).__name__})") from e
        finally:
            if self._client is None:
                await c.aclose()
        _record(path, started, "error" if r.status_code >= 500 else "refused" if r.status_code >= 400 else "ok")
        if r.status_code in (401, 403):
            raise ToolDenied(r.status_code, "accès refusé par l'API pour cet utilisateur")
        if r.status_code == 404:
            raise ToolDenied(404, "introuvable ou non accessible pour cet utilisateur")
        if r.status_code == 429:
            raise ToolError("limite d'appels atteinte, réessayez dans un instant")
        if r.status_code >= 500:
            raise ToolError(f"API en erreur ({r.status_code})")
        if r.status_code >= 400:
            raise ToolError(f"requête refusée ({r.status_code})")
        return r.json()

    async def send(self, method: str, path: str, token: str, *, params: dict | None = None, json_body: Any = None, headers: dict | None = None, correlation_id: str = "assistant") -> SendResult:
        """Écriture métier avec le jeton de l'utilisateur. Contrairement à `request`, le code HTTP 4xx est RENDU (409, 422… : refus définitifs que l'appelant interprète) ;
        un délai dépassé, une connexion coupée ou une erreur 5xx lèvent `WriteInDoubt` : l'effet a pu être appliqué, l'appelant doit vérifier avant de rejouer."""
        c = self._client or httpx.AsyncClient()
        started = time.monotonic()
        try:
            r = await c.request(method, self.base_url + path, params=params, json=json_body, headers={"Authorization": f"Bearer {token}", "X-Correlation-Id": correlation_id, **(headers or {})}, timeout=self.timeout)
        except httpx.HTTPError as e:
            _record(path, started, "unreachable")
            raise WriteInDoubt(f"issue inconnue ({type(e).__name__})") from e
        finally:
            if self._client is None:
                await c.aclose()
        _record(path, started, "error" if r.status_code >= 500 else "refused" if r.status_code >= 400 else "ok")
        if r.status_code >= 500:
            raise WriteInDoubt(f"service en erreur ({r.status_code})")
        if r.status_code in (401, 403):
            raise ToolDenied(r.status_code, "accès refusé par l'API pour cet utilisateur")
        try:
            body = r.json() if r.content else None
        except ValueError:
            body = None
        return SendResult(r.status_code, body, r.headers.get("idempotent-replay") == "true")

"""Fournisseur AZURE : déploiement de modèle de Microsoft Foundry avec appel de fonctions exécuté PAR NOTRE BACKEND (jamais par Foundry, qui ne peut pas joindre le localhost).

STATUT HONNÊTE : cet adaptateur est implémenté et testé avec un transport simulé (traduction des messages, classification des erreurs 401/403/429/5xx/filtre de contenu).
Il n'a JAMAIS été exécuté contre un compte Azure réel (aucun accès fourni) : tant que la configuration est vide, l'état est « NOT_CONFIGURED », jamais « READY ».
Ce chemin n'est pas un « agent Foundry publié » : la définition de l'agent et le runbook de publication sont dans docs/innovations/A6-assistant-interne/foundry/ (non déployés).

Identité : jeton Entra obtenu côté serveur (identité managée en hébergement Azure, sinon identifiants développeur) via azure-identity SI le paquet est installé ; sinon clé d'API
seulement si FOUNDRY_AUTH=api_key (déconseillé). Le jeton Keycloak de l'utilisateur n'est JAMAIS transmis à Azure.
"""
from __future__ import annotations

import asyncio
import json
import time
import uuid
from typing import Any

import httpx

from .base import ChatResult, Health, ProviderNotConfigured, ProviderRefused, ProviderUnavailable, ToolCall

SCOPE = "https://cognitiveservices.azure.com/.default"


def _to_openai(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for m in messages:
        role = m["role"]
        if role == "assistant" and m.get("tool_calls"):
            out.append({"role": "assistant", "content": m.get("content") or None,
                        "tool_calls": [{"id": c["id"], "type": "function", "function": {"name": c["name"], "arguments": json.dumps(c["arguments"], ensure_ascii=False)}} for c in m["tool_calls"]]})
        elif role == "tool":
            out.append({"role": "tool", "tool_call_id": m.get("tool_call_id", ""), "content": m["content"]})
        else:
            out.append({"role": role, "content": m.get("content") or ""})
    return out


def _usage(body: dict[str, Any]) -> dict[str, int | None] | None:
    u = body.get("usage")
    if not isinstance(u, dict):
        return None
    cached = (u.get("prompt_tokens_details") or {}).get("cached_tokens")
    return {"in": u.get("prompt_tokens"), "out": u.get("completion_tokens"), "cached": cached}


class FoundryProvider:
    name = "azure"

    def __init__(self, endpoint: str, deployment: str, api_version: str, auth: str = "entra", api_key: str = "", timeout: float = 60.0,
                 client: httpx.AsyncClient | None = None, token_getter=None, name: str | None = None):
        if name:
            self.name = name                         # second déploiement Azure : « azure2 » (jamais confondu avec le principal)
        self._capabilities: dict[str, Any] = {}
        self.endpoint, self.deployment, self.api_version = endpoint.rstrip("/"), deployment, api_version
        self.auth, self.api_key, self.timeout = auth, api_key, timeout
        self._client = client
        self._token_getter = token_getter           # injection pour les tests ; sinon azure-identity
        self._token: tuple[str, float] | None = None
        self.last_verified_at: str | None = None   # renseigné UNIQUEMENT après un appel réussi

    # ---- configuration -------------------------------------------------------------------------------------------------------
    def config_problem(self) -> str | None:
        missing = [n for n, v in (("FOUNDRY_ENDPOINT", self.endpoint), ("FOUNDRY_DEPLOYMENT", self.deployment), ("FOUNDRY_API_VERSION", self.api_version)) if not v]
        if missing:
            return "configuration incomplète : " + ", ".join(missing)
        if self.auth == "api_key" and not self.api_key:
            return "FOUNDRY_AUTH=api_key sans FOUNDRY_API_KEY"
        if self.auth == "entra" and self._token_getter is None:
            try:
                import azure.identity  # noqa: F401
            except ImportError:
                return "FOUNDRY_AUTH=entra mais le paquet azure-identity n'est pas installé"
        if self.auth not in ("entra", "api_key"):
            return "FOUNDRY_AUTH doit valoir entra ou api_key"
        return None

    async def _headers(self) -> dict[str, str]:
        if self.auth == "api_key":
            return {"api-key": self.api_key}
        if self._token and self._token[1] - 60 > time.time():
            return {"Authorization": f"Bearer {self._token[0]}"}
        if self._token_getter is not None:
            token, exp = await self._token_getter()
        else:
            from azure.identity import DefaultAzureCredential  # import tardif : dépendance facultative

            cred = DefaultAzureCredential()
            tok = await asyncio.to_thread(cred.get_token, SCOPE)
            token, exp = tok.token, float(tok.expires_on)
        self._token = (token, exp)
        return {"Authorization": f"Bearer {token}"}

    # ---- génération ----------------------------------------------------------------------------------------------------------
    async def chat(self, messages, tools, *, timeout: float | None = None) -> ChatResult:
        problem = self.config_problem()
        if problem:
            raise ProviderNotConfigured(problem)
        body: dict[str, Any] = {"messages": _to_openai(messages), "temperature": 0}
        if tools:
            body["tools"] = tools
        url = f"{self.endpoint}/openai/deployments/{self.deployment}/chat/completions"
        c = self._client or httpx.AsyncClient()
        try:
            r = await c.post(url, params={"api-version": self.api_version}, json=body, headers=await self._headers(), timeout=timeout or self.timeout)
        except httpx.TimeoutException as e:
            raise ProviderUnavailable("timeout", "Azure n'a pas répondu à temps") from e
        except httpx.HTTPError as e:
            raise ProviderUnavailable("network", f"Azure injoignable ({type(e).__name__})") from e
        finally:
            if self._client is None:
                await c.aclose()
        return self._parse(r)

    def _parse(self, r: httpx.Response) -> ChatResult:
        if r.status_code == 429:
            ra = r.headers.get("retry-after")
            raise ProviderUnavailable("rate_limited", "limite de débit Azure", float(ra) if ra and ra.replace(".", "", 1).isdigit() else None)
        if r.status_code in (401, 403):
            raise ProviderRefused("unauthorized" if r.status_code == 401 else "forbidden", f"Azure a refusé l'identité du service ({r.status_code})")
        if r.status_code == 400:
            code = ""
            try:
                code = (r.json().get("error") or {}).get("code", "")
            except ValueError:
                pass
            if code == "content_filter":
                raise ProviderRefused("safety", "filtre de contenu Azure")
            raise ProviderUnavailable("server", f"requête refusée par Azure ({code or 400})")
        if r.status_code >= 500:
            raise ProviderUnavailable("server", f"Azure a répondu {r.status_code}")
        if r.status_code != 200:
            raise ProviderUnavailable("server", f"réponse inattendue {r.status_code}")
        body_json = r.json()
        choice = (body_json.get("choices") or [{}])[0]
        if choice.get("finish_reason") == "content_filter":
            raise ProviderRefused("safety", "réponse bloquée par le filtre de contenu")
        msg = choice.get("message", {})
        calls = []
        for tc in msg.get("tool_calls") or []:
            fn = tc.get("function", {})
            try:
                args = json.loads(fn.get("arguments") or "{}")
            except ValueError:
                args = {}
            calls.append(ToolCall(id=tc.get("id") or f"call_{uuid.uuid4().hex[:10]}", name=fn.get("name", ""), arguments=args if isinstance(args, dict) else {}))
        self.last_verified_at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        return ChatResult(text=(msg.get("content") or "").strip(), tool_calls=calls, provider=self.name, model=self.deployment, truncated=choice.get("finish_reason") == "length", usage=_usage(body_json))

    async def health(self) -> Health:
        problem = self.config_problem()
        if problem:
            return Health(configured=False, ready=False, state="NOT_CONFIGURED", detail=problem)
        # Configuré : « prêt » seulement après un appel RÉUSSI (smoke test) ; avant, l'état reste « non vérifié ».
        if self.last_verified_at:
            return Health(configured=True, ready=True, state="READY", detail=f"dernier appel réussi : {self.last_verified_at}", capabilities=dict(self._capabilities))
        return Health(configured=True, ready=False, state="UNVERIFIED", detail="configuré mais aucun appel réussi : lancer le test de fumée (scripts/foundry_smoke.py)")

    @property
    def capabilities(self) -> dict[str, Any]:
        return dict(self._capabilities)

    async def probe(self) -> dict[str, Any]:
        """Test RÉEL des capacités (réponse en français, appel d'un outil typé) : seul ce test autorise à déclarer « appel d'outils » pour ce fournisseur."""
        return await run_probe(self)


async def run_probe(provider: Any) -> dict[str, Any]:
    started = time.time()
    res: dict[str, Any] = {"model": getattr(provider, "deployment", getattr(provider, "model", "?"))}
    try:
        r = await provider.chat([{"role": "system", "content": "Réponds en français, en une phrase."}, {"role": "user", "content": "Dis bonjour."}], [])
        res["french_reply"] = bool(r.text)
        tool = {"type": "function", "function": {"name": "get_time", "description": "Donne l'heure", "parameters": {"type": "object", "properties": {"zone": {"type": "string", "enum": ["Europe/Paris"]}}, "required": ["zone"]}}}
        r2 = await provider.chat([{"role": "user", "content": "Quelle heure est-il à Paris ? Utilise l'outil."}], [tool])
        res["tool_calling"] = any(c.name == "get_time" for c in r2.tool_calls)
        res["usage_reported"] = r.usage is not None
    except (ProviderUnavailable, ProviderNotConfigured, ProviderRefused) as e:
        res["error"] = str(e)[:200]
    res["tested_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    res["duration_s"] = round(time.time() - started, 1)
    provider._capabilities = res
    return res


class OpenRouterProvider(FoundryProvider):
    """OpenRouter (API compatible OpenAI) : FACULTATIF, NOT_CONFIGURED sans clé. Les données internes n'y partent JAMAIS par défaut (voir la politique de données du routeur)."""

    def __init__(self, base_url: str, model: str, api_key: str, timeout: float = 60.0, client: httpx.AsyncClient | None = None):
        super().__init__(base_url, model, "n/a", "api_key", api_key, timeout, client, name="openrouter")

    def config_problem(self) -> str | None:
        missing = [n for n, v in (("ASSISTANT_OPENROUTER_API_KEY", self.api_key), ("ASSISTANT_OPENROUTER_MODEL", self.deployment)) if not v]
        return ("configuration incomplète : " + ", ".join(missing)) if missing else None

    async def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.api_key}"}

    async def chat(self, messages, tools, *, timeout: float | None = None) -> ChatResult:
        problem = self.config_problem()
        if problem:
            raise ProviderNotConfigured(problem)
        body: dict[str, Any] = {"model": self.deployment, "messages": _to_openai(messages), "temperature": 0}
        if tools:
            body["tools"] = tools
        c = self._client or httpx.AsyncClient()
        try:
            r = await c.post(f"{self.endpoint}/chat/completions", json=body, headers=await self._headers(), timeout=timeout or self.timeout)
        except httpx.TimeoutException as e:
            raise ProviderUnavailable("timeout", "OpenRouter n'a pas répondu à temps") from e
        except httpx.HTTPError as e:
            raise ProviderUnavailable("network", f"OpenRouter injoignable ({type(e).__name__})") from e
        finally:
            if self._client is None:
                await c.aclose()
        return self._parse(r)

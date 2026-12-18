"""Fournisseur LOCAL : Ollama (modèle Llama déjà installé). Appel d'outils natif de l'API /api/chat ; aucune interprétation libre du texte comme commande.

Le modèle n'est JAMAIS téléchargé ici (plusieurs Go) : il doit être installé pendant un setup explicite (`ollama pull`). Le démarrage à froid (chargement en mémoire) peut durer
une minute : c'est pourquoi les demandes de l'utilisateur sont des tâches asynchrones. Les capacités (appel d'outils, JSON) ne sont affichées qu'après un test réel (`probe`).
"""
from __future__ import annotations

import time
import uuid
from typing import Any

import httpx

from .base import ChatResult, Health, ProviderNotConfigured, ProviderUnavailable, ToolCall


def _to_ollama(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for m in messages:
        role = m["role"]
        if role == "assistant" and m.get("tool_calls"):
            out.append({"role": "assistant", "content": m.get("content") or "",
                        "tool_calls": [{"function": {"name": c["name"], "arguments": c["arguments"]}} for c in m["tool_calls"]]})
        elif role == "tool":
            out.append({"role": "tool", "tool_name": m.get("name", ""), "content": m["content"]})
        else:
            out.append({"role": role, "content": m.get("content") or ""})
    return out


class OllamaProvider:
    name = "local"

    def __init__(self, base_url: str, model: str, timeout: float = 180.0, num_ctx: int = 8192, client: httpx.AsyncClient | None = None, max_tokens: int = 800):
        self.base_url, self.model, self.timeout, self.num_ctx, self.max_tokens = base_url.rstrip("/"), model, timeout, num_ctx, max_tokens
        self._client = client
        self._capabilities: dict[str, Any] = {}

    def _http(self) -> httpx.AsyncClient:
        return self._client or httpx.AsyncClient()

    async def chat(self, messages, tools, *, timeout: float | None = None) -> ChatResult:
        body: dict[str, Any] = {"model": self.model, "stream": False, "keep_alive": "30m", "messages": _to_ollama(messages), "options": {"temperature": 0, "num_ctx": self.num_ctx, "num_predict": self.max_tokens}}   # num_predict borne la génération : sans plafond, un modèle de 3 B en boucle de répétition (température 0) produit des milliers de jetons jusqu'au délai de 180 s
        if tools:
            body["tools"] = tools
        c = self._http()
        try:
            r = await c.post(f"{self.base_url}/api/chat", json=body, timeout=timeout or self.timeout)
        except httpx.TimeoutException as e:
            raise ProviderUnavailable("timeout", "le modèle local n'a pas répondu à temps") from e
        except httpx.HTTPError as e:
            raise ProviderUnavailable("network", f"Ollama injoignable ({type(e).__name__})") from e
        finally:
            if self._client is None:
                await c.aclose()
        if r.status_code == 404:
            raise ProviderNotConfigured(f"modèle local « {self.model} » non installé (ollama pull {self.model})")
        if r.status_code >= 500:
            raise ProviderUnavailable("server", f"Ollama a répondu {r.status_code}")
        if r.status_code != 200:
            raise ProviderUnavailable("server", f"réponse inattendue {r.status_code}")
        body_json = r.json()
        msg = body_json.get("message", {})
        calls = []
        for tc in msg.get("tool_calls") or []:
            fn = tc.get("function", {})
            args = fn.get("arguments") or {}
            if isinstance(args, str):
                import json
                try:
                    args = json.loads(args)
                except ValueError:
                    args = {}
            calls.append(ToolCall(id=tc.get("id") or f"call_{uuid.uuid4().hex[:10]}", name=fn.get("name", ""), arguments=args if isinstance(args, dict) else {}))
        return ChatResult(text=(msg.get("content") or "").strip(), tool_calls=calls, provider=self.name, model=self.model, truncated=body_json.get("done_reason") == "length",
                          usage={"in": body_json.get("prompt_eval_count"), "out": body_json.get("eval_count"), "cached": None})

    async def health(self) -> Health:
        c = self._http()
        try:
            r = await c.get(f"{self.base_url}/api/tags", timeout=4.0)
        except httpx.HTTPError as e:
            return Health(configured=True, ready=False, state="UNREACHABLE", detail=f"Ollama injoignable ({type(e).__name__})")
        finally:
            if self._client is None:
                await c.aclose()
        if r.status_code != 200:
            return Health(configured=True, ready=False, state="UNREACHABLE", detail=f"Ollama a répondu {r.status_code}")
        names = {m.get("name") for m in r.json().get("models", [])}
        if self.model not in names:
            return Health(configured=True, ready=False, state="MODEL_MISSING", detail=f"modèle « {self.model} » non installé ; installés : {', '.join(sorted(n for n in names if n)) or 'aucun'}")
        return Health(configured=True, ready=True, state="READY", detail=f"modèle « {self.model} » installé", capabilities=dict(self._capabilities))

    async def probe(self) -> dict[str, Any]:
        """Test RÉEL des capacités annoncées : réponse en français et appel d'un outil typé. Lent à froid (chargement du modèle) : à lancer en tâche de fond."""
        started = time.time()
        res: dict[str, Any] = {"model": self.model}
        try:
            r = await self.chat([{"role": "system", "content": "Réponds en français, en une phrase."}, {"role": "user", "content": "Dis bonjour."}], [], timeout=self.timeout)
            res["french_reply"] = bool(r.text)
            tool = {"type": "function", "function": {"name": "get_time", "description": "Donne l'heure", "parameters": {"type": "object", "properties": {"zone": {"type": "string", "enum": ["Europe/Paris"]}}, "required": ["zone"]}}}
            r2 = await self.chat([{"role": "user", "content": "Quelle heure est-il à Paris ? Utilise l'outil."}], [tool], timeout=self.timeout)
            res["tool_calling"] = any(c.name == "get_time" for c in r2.tool_calls)
        except (ProviderUnavailable, ProviderNotConfigured) as e:
            res["error"] = str(e)
        res["tested_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        res["duration_s"] = round(time.time() - started, 1)
        self._capabilities = res
        return res

    @property
    def capabilities(self) -> dict[str, Any]:
        return dict(self._capabilities)

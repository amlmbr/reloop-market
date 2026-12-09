"""Rédaction d'une réponse documentaire par le modèle fine-tuné (Ollama), à partir des extraits retrouvés, puis VÉRIFICATION avant affichage.

La réponse n'est gardée que si elle cite un des documents fournis et n'avance aucun nombre absent des extraits ; sinon `None` et l'appelant montre l'extrait
tel quel. Le refus (« je ne trouve pas ») est gardé. Cette vérification n'attrape pas toutes les erreurs : une phrase fausse sans nombre peut passer.
"""
from __future__ import annotations

import logging
import re

import httpx

from .rag_prompt import REFUSAL, messages


def checked(text: str, question: str, hits: list[dict]) -> str | None:
    if not text:
        return None
    if "ne trouve pas cette information" in text:
        return REFUSAL
    if not any(h["document_id"] in text for h in hits):
        return None
    body = re.sub(r"\(\s*source[^)]*\)", "", text, flags=re.I)
    body = re.sub(r"(?m)^\s*\d+[.)]\s", "", body)                      # numéros d'une liste : pas des faits
    body = re.sub(r"\b\d\)\s", "", body)
    known = set(re.findall(r"\d+", question + " " + " ".join(h["excerpt"] for h in hits)))
    return text if set(re.findall(r"\d+", body)) <= known else None


def cited(text: str, hits: list[dict]) -> dict:
    """L'extrait dont le document est cité dans la réponse (à défaut, le mieux classé)."""
    return next((h for h in hits if h["document_id"] in text), hits[0])


def present(written: str, hits: list[dict]) -> str:
    """Un refus montre aussi le passage le plus proche, annoncé comme tel : le modèle refuse parfois à tort (environ 1 fois sur 5 sur le jeu de mesure)."""
    if written != REFUSAL:
        return written
    h = hits[0]
    return (f"{REFUSAL}\nPassage le plus proche, qui ne répond peut-être pas à votre question : {h['excerpt']}\n"
            f"(Source : {h['document_id']}, version {h['version']}, section « {h['section']} »)")


class RagWriter:
    def __init__(self, url: str, model: str, timeout: float = 90.0, client: httpx.AsyncClient | None = None):
        self.url, self.model, self.timeout = url.rstrip("/"), model, timeout
        self._http = client

    async def write(self, question: str, hits: list[dict]) -> str | None:
        if self._http is None:
            self._http = httpx.AsyncClient()
        try:
            r = await self._http.post(f"{self.url}/api/chat", timeout=self.timeout, json={
                "model": self.model, "messages": messages(question, hits), "stream": False, "options": {"temperature": 0, "num_predict": 300, "num_ctx": 4096}})
            r.raise_for_status()
            text = r.json()["message"]["content"].strip()
        except (httpx.HTTPError, KeyError, ValueError) as e:
            logging.getLogger("reloop.assistant").warning("modèle de rédaction indisponible : %s", type(e).__name__)
            return None
        return checked(text, question, hits)

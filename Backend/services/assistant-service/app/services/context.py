"""Contexte, mémoire et cache de l'assistant.

Cinq choses DISTINCTES (jamais mélangées) :
1. l'HISTORIQUE de conversation : canonique, indépendant du fournisseur (messages {role, content}, appels d'outils et résultats déjà autorisés). Changer de fournisseur reconstruit un contexte
   COMPATIBLE à partir de lui : consigne, contraintes, actions déjà exécutées et dernière demande sont conservées ;
2. les PRÉFÉRENCES explicites (table `user_preferences`, supprimables) : jamais déduites de l'historique ;
3. le cache de RÉPONSES (ci-dessous) : réponses DOCUMENTAIRES seulement, isolées par utilisateur, public, droits, version du corpus et fournisseur ;
4. le cache de consigne du FOURNISSEUR (prompt caching) : géré par le fournisseur, jamais partagé d'un fournisseur à l'autre ; on ne MESURE que ce qu'il rapporte (jetons servis par le cache) ;
5. (le cache documentaire du corpus est celui du chargement des fiches : version portée par `Corpus.version`).

Un prix, une disponibilité ou un stock ne sort JAMAIS d'un cache : ils sont relus dans les API au moment de répondre et au moment d'écrire.
"""
from __future__ import annotations

import hashlib
import math
import time
from collections import OrderedDict
from typing import Any

CHARS_PER_TOKEN = 3.5
DOCUMENTARY_TOOLS = frozenset({"search_authorized_documents", "search_help_documents"})
POLICY_VERSION = "2026-12-16.1"            # à incrémenter à chaque changement de politique de réponse : invalide tout le cache de réponses


def estimate_tokens(text: str) -> int:
    return math.ceil(len(text or "") / CHARS_PER_TOKEN)


def build_messages(system_prompt: str, history: list[dict[str, Any]], executed: list[dict[str, Any]], budget_tokens: int, keep_last: int = 6) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Messages à envoyer : consigne + historique tel quel s'il tient dans le budget ; sinon RÉSUMÉ CONTRÔLÉ des messages anciens (extractif, produit par le code : le modèle ne résume pas,
    donc n'invente rien) suivi des derniers messages. Les actions déjà exécutées et la dernière demande sont toujours conservées. Retourne (messages, notes)."""
    base = [{"role": "system", "content": system_prompt}]
    msgs = [{"role": m["role"], "content": m["content"]} for m in history]
    total = estimate_tokens(system_prompt) + sum(estimate_tokens(m["content"]) for m in msgs)
    notes: dict[str, Any] = {"history_messages": len(msgs), "estimated_tokens": total, "budget_tokens": budget_tokens, "summarised": False}
    done = _executed_block(executed)
    if total <= budget_tokens:
        out = base + msgs
        if done:
            out.insert(1, {"role": "system", "content": done})
        return out, notes
    recent = msgs[-keep_last:] if len(msgs) > keep_last else msgs
    while len(recent) > 1 and estimate_tokens(system_prompt) + sum(estimate_tokens(m["content"]) for m in recent) > budget_tokens * 0.8:
        recent = recent[1:]
    older = msgs[: len(msgs) - len(recent)]
    asked = [m["content"].strip().replace("\n", " ")[:120] for m in older if m["role"] == "user"][-8:]
    summary = ("Résumé contrôlé de l'historique antérieur (produit par le code, non par le modèle ; ne rien en déduire au-delà) : "
               + (f"demandes précédentes de l'utilisateur : {' | '.join(asked)}." if asked else "aucune demande antérieure conservée."))
    out = base + [{"role": "system", "content": summary}] + ([{"role": "system", "content": done}] if done else []) + recent
    notes.update(summarised=True, kept_messages=len(recent), dropped_messages=len(older), estimated_tokens_after=sum(estimate_tokens(m["content"]) for m in out))
    return out, notes


def _executed_block(executed: list[dict[str, Any]]) -> str:
    if not executed:
        return ""
    lines = [f"- {e['name']} ({e.get('summary') or 'ok'})" for e in executed[-8:]]
    return "Actions DÉJÀ exécutées dans cette conversation (ne pas les refaire) :\n" + "\n".join(lines)


class ResponseCache:
    """Cache de réponses DOCUMENTAIRES : mémoire du processus, durée de vie courte, taille bornée. La clé contient l'utilisateur, le public, les droits, la version du corpus, la politique et le fournisseur :
    un changement de rôle, de corpus ou de politique, ou un autre fournisseur, ne retrouve jamais l'ancienne entrée. Une entrée n'est servie que si toutes ses sources restent lisibles par les droits actuels."""

    def __init__(self, ttl_seconds: float = 600.0, max_entries: int = 200, clock=time.monotonic):
        self.ttl, self.max, self._clock = ttl_seconds, max_entries, clock
        self._d: OrderedDict[str, tuple[float, dict[str, Any]]] = OrderedDict()
        self.hits = self.misses = 0

    @staticmethod
    def key(sub: str, audience: str, roles: frozenset[str] | set[str], corpus_version: str, provider: str, message: str) -> str:
        norm = " ".join(message.lower().split())
        raw = "|".join([sub, audience, ",".join(sorted(roles)), corpus_version, POLICY_VERSION, provider, norm])
        return hashlib.sha256(raw.encode()).hexdigest()

    def get(self, k: str) -> dict[str, Any] | None:
        e = self._d.get(k)
        if e is None or self._clock() - e[0] > self.ttl:
            self._d.pop(k, None)
            self.misses += 1
            return None
        self._d.move_to_end(k)
        self.hits += 1
        return e[1]

    def put(self, k: str, value: dict[str, Any]) -> None:
        self._d[k] = (self._clock(), value)
        self._d.move_to_end(k)
        while len(self._d) > self.max:
            self._d.popitem(last=False)

    def purge_user(self, sub: str) -> int:
        """Suppression des réponses d'un utilisateur (changement de droits, suppression de conversation) : les entrées portent leur propriétaire."""
        gone = [k for k, (_, v) in self._d.items() if v.get("_owner") == sub]
        for k in gone:
            self._d.pop(k, None)
        return len(gone)


def cacheable(result: dict[str, Any], tools_used: set[str]) -> bool:
    """Seule une réponse terminée, SANS action ni écriture, issue UNIQUEMENT d'outils documentaires, peut être mise en cache : jamais un prix, un stock, une commande ni un brouillon."""
    return (result.get("state") == "done" and bool(tools_used) and tools_used <= DOCUMENTARY_TOOLS and not result.get("actions") and bool(result.get("text"))
            and any(s.get("document_id") for s in result.get("sources", [])))

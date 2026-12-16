"""Conversations et tâches de l'assistant : propriété (une conversation, une tâche ou une action d'un autre utilisateur est introuvable), une demande à la fois par conversation,
rejeu idempotent d'une demande de chat. La tâche s'exécute en arrière-plan (TaskRunner) ; l'état est lu dans la base.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import time

from ..core import metrics as M
from ..exceptions import Conflict, NotFound
from ..repositories.assistant_repository import Repository
from ..security.dependencies import Caller
from .agent import Agent, User
from .task_runner import TaskRunner


class ConversationService:
    def __init__(self, repo: Repository, runner: TaskRunner, agent: Agent, audience: str = "staff"):
        self.repo, self.runner, self.agent, self.audience = repo, runner, agent, audience       # public : « staff » ou « customer » (jamais mélangés)

    async def chat(self, c: Caller, message: str, conversation_id: str | None, idem: str | None, ui_language: str | None = None) -> dict:
        if not idem:
            return await self._start(c, message, conversation_id, ui_language)
        request_hash = hashlib.sha256(json.dumps([message, conversation_id], ensure_ascii=False).encode("utf-8")).hexdigest()
        existing = await self.repo.claim_submission(c.sub, self.audience, idem, request_hash)
        if existing is not None:
            if existing["request_hash"] != request_hash:
                raise Conflict("IDEMPOTENCY_KEY_REUSED", "cette Idempotency-Key a déjà servi pour une demande différente")
            if existing["task_id"] is None:
                raise Conflict("REQUEST_IN_PROGRESS", "une demande avec cette clé est en cours de prise en charge")
            return {"task_id": existing["task_id"], "conversation_id": existing["conversation_id"], "replayed": True}   # un rejeu ne relance rien
        try:
            started = await self._start(c, message, conversation_id, ui_language)
        except BaseException:
            await self.repo.release_submission(c.sub, self.audience, idem)
            raise
        await self.repo.complete_submission(c.sub, self.audience, idem, started["task_id"], started["conversation_id"])
        return started

    async def _start(self, c: Caller, message: str, conversation_id: str | None, ui_language: str | None = None) -> dict:
        if conversation_id:
            conv = await self.repo.get_conversation(c.sub, conversation_id, self.audience)
            if conv is None:
                raise NotFound()
            conv_id = conv["id"]
            if await self.repo.running_task(conv_id):
                raise Conflict("TASK_RUNNING", "une demande est déjà en cours dans cette conversation")
        else:
            conv_id = await self.repo.create_conversation(c.sub, message[:60], self.audience)
        await self.repo.add_message(conv_id, "user", message)
        task_id = await self.repo.create_task(conv_id, c.sub, self.audience)
        self.runner.running[task_id] = asyncio.create_task(self.runner.run_task(task_id, conv_id, User(c.sub, c.username, c.roles, c.token, ui_language), self.repo, self.agent))
        return {"task_id": task_id, "conversation_id": conv_id, "replayed": False}

    async def get_task(self, c: Caller, tid: str) -> dict:
        t = await self.repo.get_task(c.sub, tid, self.audience)
        if t is None:
            raise NotFound()
        t["actions"] = await self.repo.actions_for_task(tid)
        t.pop("owner_sub", None)
        return t

    async def cancel_task(self, c: Caller, tid: str) -> dict:
        t = await self.repo.get_task(c.sub, tid, self.audience)
        if t is None:
            raise NotFound()
        if t["state"] not in ("queued", "running", "awaiting_approval"):
            raise Conflict("TASK_FINISHED", f"tâche déjà « {t['state']} »")
        job = self.runner.running.get(tid)
        if job:
            job.cancel()
        await self.repo.set_task(tid, state="cancelled", error="annulée par l'utilisateur")
        return {"task_id": tid, "state": "cancelled"}

    async def resume_task(self, c: Caller, tid: str) -> dict:
        """Reprend une tâche INTERROMPUE (redémarrage du service) : même identifiant de tâche, donc mêmes clés d'idempotence : une écriture déjà faite (brouillon, action) n'est jamais doublée."""
        claimed = await self.repo.claim_resume(c.sub, tid, self.audience)
        if claimed is None:
            t = await self.repo.get_task(c.sub, tid, self.audience)
            if t is None:
                raise NotFound()
            raise Conflict("TASK_NOT_INTERRUPTED", f"seule une tâche interrompue se reprend (état : « {t['state']} »)")
        await self.repo.add_step(tid, {"at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "type": "resume", "label": f"reprise n°{claimed['resume_count']} par {c.username}"})
        self.runner.running[tid] = asyncio.create_task(self.runner.run_task(tid, claimed["conversation_id"], User(c.sub, c.username, c.roles, c.token), self.repo, self.agent))
        return {"task_id": tid, "conversation_id": claimed["conversation_id"], "resumed": True, "resume_count": claimed["resume_count"]}

    async def conversations(self, c: Caller) -> dict:
        return {"items": await self.repo.list_conversations(c.sub, audience=self.audience)}

    async def conversation(self, c: Caller, cid: str) -> dict:
        conv = await self.repo.get_conversation(c.sub, cid, self.audience)
        if conv is None:
            raise NotFound()
        return {**conv, "messages": await self.repo.messages(cid)}

    async def delete_conversation(self, c: Caller, cid: str) -> None:
        if not await self.repo.delete_conversation(c.sub, cid, self.audience):
            raise NotFound()

    async def ack_action(self, c: Caller, aid: str, state: str, detail: str | None) -> dict:
        row = await self.repo.ack_ui_action(c.sub, aid, state, detail)
        M.UI_ACTIONS.labels(state).inc()
        return row

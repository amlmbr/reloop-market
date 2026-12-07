"""Idempotence du chat : la clé vit dans le dépôt (la base), donc un service redémarré ne relance rien. La base réelle est exercée par
tests/integration/assistant/test_chat_idempotency.py."""
import asyncio
from types import SimpleNamespace

import pytest

from app.exceptions import Conflict
from app.services.conversation_service import ConversationService

from conftest import MemoryRepo

CALLER = SimpleNamespace(sub="u1", username="u1", roles=frozenset({"admin"}), token="t")


class Runner:
    def __init__(self):
        self.running = {}
        self.started = []

    async def run_task(self, task_id, *_):
        self.started.append(task_id)


def run(coroutine):
    return asyncio.run(coroutine)


def test_the_same_key_replays_even_after_a_restart():
    async def scenario():
        repo, first = MemoryRepo(), Runner()
        a = await ConversationService(repo, first, agent=None).chat(CALLER, "bonjour", None, "cle-12345678")
        restarted = Runner()   # nouveau processus : plus rien en mémoire, seule la base reste
        b = await ConversationService(repo, restarted, agent=None).chat(CALLER, "bonjour", None, "cle-12345678")
        await asyncio.sleep(0)
        assert b == {"task_id": a["task_id"], "conversation_id": a["conversation_id"], "replayed": True}
        assert first.started == [a["task_id"]] and restarted.started == []

    run(scenario())


def test_a_key_reused_for_another_message_is_refused():
    async def scenario():
        service = ConversationService(MemoryRepo(), Runner(), agent=None)
        await service.chat(CALLER, "bonjour", None, "cle-12345678")
        with pytest.raises(Conflict) as refused:
            await service.chat(CALLER, "autre demande", None, "cle-12345678")
        assert refused.value.code == "IDEMPOTENCY_KEY_REUSED"

    run(scenario())


def test_a_failed_submission_can_be_sent_again():
    async def scenario():
        repo = MemoryRepo()
        service = ConversationService(repo, Runner(), agent=None)
        original = repo.create_task

        async def broken(*args, **kwargs):
            raise RuntimeError("base indisponible")

        repo.create_task = broken
        with pytest.raises(RuntimeError):
            await service.chat(CALLER, "bonjour", None, "cle-12345678")
        repo.create_task = original
        assert (await service.chat(CALLER, "bonjour", None, "cle-12345678"))["replayed"] is False

    run(scenario())

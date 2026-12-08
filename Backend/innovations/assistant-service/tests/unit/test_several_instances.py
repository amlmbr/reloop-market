"""Plusieurs instances : une annulation ou un arrêt se voit par la base, jamais seulement par la mémoire d'une instance."""
import asyncio

import pytest

from app.services.agent import Agent
from app.services.task_runner import TaskRunner


class Endless:
    """Agent qui travaille tant qu'on ne l'arrête pas."""
    started = False

    async def run(self, *_):
        Endless.started = True
        await asyncio.sleep(60)


async def launched(repo):
    runner = TaskRunner(type("S", (), {"task_timeout_seconds": 120})())
    cid = await repo.create_conversation("u1", "essai")
    tid = await repo.create_task(cid, "u1")
    runner.running[tid] = asyncio.create_task(runner.run_task(tid, cid, None, repo, Endless()))
    await asyncio.sleep(0.05)
    return runner, tid


def test_a_cancellation_written_by_another_instance_stops_the_job(repo):
    async def scenario():
        runner, tid = await launched(repo)
        job = runner.running[tid]
        await runner.tick(repo, 30)
        assert not job.done()                                   # rien d'annulé : le travail continue
        await repo.set_task(tid, state="cancelled")             # ce qu'écrit l'autre instance
        await runner.tick(repo, 30)
        with pytest.raises(asyncio.CancelledError):
            await job
        assert repo.tasks[tid]["state"] == "cancelled" and not runner.running

    asyncio.run(scenario())


def test_no_further_step_runs_once_the_task_is_cancelled_elsewhere(repo):
    async def scenario():
        cid = await repo.create_conversation("u1", "essai")
        tid = await repo.create_task(cid, "u1")
        agent = Agent.__new__(Agent)
        agent.repo = repo
        await agent._step(tid, "tool", "outil : exécution")
        await repo.set_task(tid, state="cancelled")
        with pytest.raises(asyncio.CancelledError):
            await agent._step(tid, "tool", "outil suivant : exécution")

    asyncio.run(scenario())


def test_an_instance_that_stops_leaves_its_tasks_resumable_not_cancelled(repo):
    async def scenario():
        runner, tid = await launched(repo)
        job = runner.running[tid]
        await runner.stop(repo)
        assert job.done()                                       # plus aucune écriture en cours : la base peut être fermée
        with pytest.raises(asyncio.CancelledError):
            await job
        assert repo.tasks[tid]["state"] == "interrupted"

    asyncio.run(scenario())

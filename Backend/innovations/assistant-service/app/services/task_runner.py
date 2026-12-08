"""Exécution des tâches de l'assistant en arrière-plan : une tâche = une demande de chat ; l'état est suivi dans la base, jamais dans le navigateur.

`running` garde les tâches asyncio de CETTE instance. Avec plusieurs instances, tout ce qui doit se voir d'une instance à l'autre est en base :
annulation, signe de vie (`watch`) et idempotence des demandes (table chat_submissions).
"""
from __future__ import annotations

import asyncio
import logging
import time

from ..clients.providers.base import AllProvidersUnavailable
from ..core import metrics as M
from ..core.config import Settings
from .agent import Agent, User


class TaskRunner:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.running: dict[str, asyncio.Task] = {}

    async def tick(self, repo_, stale_after: float) -> int:
        """Signale ses tâches comme vivantes, arrête celles annulées ailleurs, rend reprenables celles d'une instance disparue."""
        for task_id in await repo_.heartbeat(list(self.running)):
            job = self.running.get(task_id)
            if job:
                job.cancel()
        return await repo_.fail_stale_tasks(stale_after)

    async def watch(self, repo_, interval: float, stale_after: float) -> None:
        while True:
            await asyncio.sleep(interval)
            try:
                await self.tick(repo_, stale_after)
            except Exception as e:  # noqa: BLE001 : base momentanément absente, le tour suivant réessaie
                logging.getLogger("reloop.assistant").warning("surveillance des tâches impossible ce tour-ci : %s", e)

    async def stop(self, repo_) -> None:
        jobs = list(self.running.items())
        try:
            await repo_.interrupt_tasks([task_id for task_id, _ in jobs])
        except Exception as e:  # noqa: BLE001 : sans base, le signe de vie manquant fera le même travail
            logging.getLogger("reloop.assistant").warning("tâches non marquées à l'arrêt : %s", e)
        for _, job in jobs:
            job.cancel()
        if jobs:          # attendre leur fin : la base est fermée juste après
            await asyncio.wait([job for _, job in jobs], timeout=5)

    async def run_task(self, task_id: str, conv_id: str, user: User, repo_, agent: Agent) -> None:
        t0 = time.monotonic()
        provider = "none"
        try:
            await repo_.set_task(task_id, state="running")
            result = await asyncio.wait_for(agent.run(task_id, conv_id, user), timeout=self.settings.task_timeout_seconds)
            provider = result.get("provider") or "none"
            if result.get("text"):
                await repo_.add_message(conv_id, "assistant", result["text"], result.get("provider"), result.get("model"), task_id)
            await repo_.set_task(task_id, state=result.get("state", "done"), result=result)
            if result.get("usage") and hasattr(repo_, "record_task_usage"):
                u = result["usage"]
                await repo_.record_task_usage(task_id, u.get("steps", 0), u.get("tokens_in", 0), u.get("tokens_out", 0), {"limit_hit": u.get("limit_hit"), "truncated": u.get("truncated"), "cost_eur_estimated": u.get("cost_eur_estimated")})
            M.TASKS.labels(result.get("state", "done"), provider).inc()
        except asyncio.CancelledError:
            await repo_.set_task(task_id, state="cancelled", error="annulée par l'utilisateur")
            M.TASKS.labels("cancelled", provider).inc()
            raise
        except AllProvidersUnavailable as e:
            await repo_.set_task(task_id, state="failed", error=str(e)[:500], result={"text": "L'assistant est momentanément indisponible : " + "; ".join(e.causes)[:400], "state": "failed", "causes": e.causes})
            M.TASKS.labels("failed", "none").inc()
        except asyncio.TimeoutError:
            await repo_.set_task(task_id, state="failed", error="délai dépassé", result={"text": "La demande a dépassé le délai maximal et a été interrompue.", "state": "failed"})
            M.TASKS.labels("failed", provider).inc()
        except Exception as e:  # noqa: BLE001
            logging.getLogger("reloop.assistant").exception("tâche en erreur")
            await repo_.set_task(task_id, state="failed", error=type(e).__name__, result={"text": "Erreur interne de l'assistant.", "state": "failed"})
            M.TASKS.labels("failed", provider).inc()
        finally:
            M.TASK_SECONDS.labels(provider).observe(time.monotonic() - t0)
            self.running.pop(task_id, None)

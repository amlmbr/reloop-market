"""Exécution des tâches de l'assistant en arrière-plan : une tâche = une demande de chat ; l'état est suivi dans la base, jamais dans le navigateur.

`running` garde les tâches asyncio en cours (annulation). L'idempotence des demandes est en base (table chat_submissions).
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

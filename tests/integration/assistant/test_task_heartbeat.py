"""Signe de vie des tâches, sur le PostgreSQL réel avec le rôle du service : les requêtes dont dépendent plusieurs instances."""
import asyncio
import importlib
import importlib.util
import sys
import uuid
from pathlib import Path

from psycopg_pool import AsyncConnectionPool

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "Backend" / "data" / "database"))
from common import env, pg_port, pg_superuser  # noqa: E402


def sql(statement: str, *params):
    with pg_superuser() as c:
        cur = c.execute(statement, params)
        return cur.fetchone() if cur.description else None


def repository_class():
    """Chargé sous un nom à part : plusieurs services ont un paquet `app`, et la campagne les exécute dans un même processus."""
    folder = ROOT / "Backend" / "services" / "assistant-service" / "app"
    if "assistant_app" not in sys.modules:
        spec = importlib.util.spec_from_file_location("assistant_app", folder / "__init__.py", submodule_search_locations=[str(folder)])
        sys.modules["assistant_app"] = module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    return importlib.import_module("assistant_app.repositories.assistant_repository").Repository


def test_heartbeat_cancellation_and_interruption_on_the_real_database():
    Repository = repository_class()
    owner = f"essai-{uuid.uuid4().hex}"

    async def scenario():
        conninfo = f"host=127.0.0.1 port={pg_port()} dbname=reloop user=assistant_svc password={env('PG_ASSISTANT_SVC_PASSWORD')}"
        async with AsyncConnectionPool(conninfo, min_size=1, max_size=2, open=False) as pool:
            repo = Repository(pool)
            cid = await repo.create_conversation(owner, "essai signe de vie")
            alive, dead, stopped = [await repo.create_task(cid, owner) for _ in range(3)]
            for tid in (alive, dead, stopped):
                await repo.set_task(tid, state="running")
            await asyncio.sleep(2)
            assert await repo.heartbeat([alive, stopped]) == []
            await repo.fail_stale_tasks(1.5)                      # seule la tâche sans signe de vie est interrompue
            states = [(await repo.get_task(owner, t))["state"] for t in (alive, dead, stopped)]
            assert states == ["running", "interrupted", "running"]
            assert await repo.add_step(alive, {"type": "essai", "label": "étape"}) == "running"
            await repo.set_task(alive, state="cancelled")
            assert await repo.heartbeat([alive]) == [alive]
            assert await repo.add_step(alive, {"type": "essai", "label": "étape"}) == "cancelled"
            assert await repo.interrupt_tasks([stopped]) == 1
            await repo.set_task(stopped, state="cancelled")      # le travail arrêté ne réécrit pas l'état « interrompue »
            assert (await repo.get_task(owner, stopped))["state"] == "interrupted"

    try:
        asyncio.run(scenario(), loop_factory=asyncio.SelectorEventLoop)          # psycopg asynchrone sous Windows
    finally:
        sql("DELETE FROM assistant.conversations WHERE owner_sub = %s", owner)

"""Plusieurs instances par service (2 par défaut, `REPLICAS=n` pour changer) (`docker-compose.replicas.yml`, voir son en-tête). Sans le répartiteur, ces tests sont ignorés (et le disent).

Les envois simultanés eux-mêmes sont dans tests/integration/*/test_burst_*.py : lancés dans cette configuration, ils traversent le répartiteur.
"""
import os
import subprocess
import sys
import time
import uuid
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "Backend" / "data" / "database"))
from common import pg_superuser  # noqa: E402

pytestmark = pytest.mark.integration   # même verrou d'exécution que les autres

COMPOSE = ["docker", "compose", "-f", "docker-compose.yml", "-f", "docker-compose.replicas.yml", "--profile", "core", "--profile", "data"]
SERVICES = {"orders-service": 8001, "stock-service": 8002, "payment-service": 8003, "catalog-service": 8004, "insights-service": 8005,
            "repairs-service": 8006, "assistant-service": 8007, "auth-service": 8008}


def run(*args: str) -> str:
    r = subprocess.run(list(args), cwd=ROOT, capture_output=True, text=True, encoding="utf-8", timeout=300)
    assert r.returncode == 0, r.stderr
    return r.stdout


def containers(service: str) -> list[str]:
    return run(*COMPOSE, "ps", "-q", service).split()


@pytest.fixture(scope="module", autouse=True)
def replicas():
    if not containers("replica-balancer"):
        pytest.skip("configuration à deux instances non démarrée (voir docker-compose.replicas.yml)")


def test_every_service_runs_twice_and_both_instances_serve():
    for service, port in SERVICES.items():
        assert len(containers(service)) == int(os.environ.get("REPLICAS", "2")), service
        for _ in range(8):
            httpx.get(f"http://127.0.0.1:{port}/health/ready", timeout=30)
    time.sleep(1)
    lines = [line.split() for line in run(*COMPOSE, "logs", "--no-log-prefix", "--tail", "2000", "replica-balancer").splitlines()]
    for service, port in SERVICES.items():
        served = {parts[1] for parts in lines if len(parts) >= 4 and parts[0] == str(port)}
        assert len(served) >= 2, (service, served)


def state_of(task_id: str) -> str:
    with pg_superuser() as c:
        return c.execute("SELECT state FROM assistant.tasks WHERE id = %s", (task_id,)).fetchone()[0]


def test_a_starting_instance_leaves_the_tasks_of_a_living_one_alone():
    """La tâche témoin est « en cours » ailleurs : tant qu'elle donne signe de vie, le redémarrage d'une instance ne la touche pas."""
    owner = f"essai-{uuid.uuid4().hex}"
    with pg_superuser() as c:
        cid = c.execute("INSERT INTO assistant.conversations (owner_sub, title) VALUES (%s, 'essai deux instances') RETURNING id", (owner,)).fetchone()[0]
        tid = c.execute("INSERT INTO assistant.tasks (conversation_id, owner_sub, state) VALUES (%s, %s, 'running') RETURNING id", (cid, owner)).fetchone()[0]
    try:
        second = containers("assistant-service")[1]
        restart = subprocess.Popen(["docker", "restart", "-t", "5", second], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        end = time.monotonic() + 45          # plus long que le délai « sans signe de vie » (30 s)
        while time.monotonic() < end:
            with pg_superuser() as c:
                c.execute("UPDATE assistant.tasks SET state = state WHERE id = %s", (tid,))          # ce que fait l'instance qui l'exécute
            time.sleep(3)
            assert state_of(tid) == "running"
        assert restart.wait(timeout=120) == 0
        end = time.monotonic() + 60          # son instance ne donne plus rien : elle devient reprenable
        while state_of(tid) == "running" and time.monotonic() < end:
            time.sleep(3)
        assert state_of(tid) == "interrupted"
    finally:
        with pg_superuser() as c:
            c.execute("DELETE FROM assistant.conversations WHERE id = %s", (cid,))

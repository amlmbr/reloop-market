"""Aides partagées (constantes, en-têtes, attente de tâche) des tests et scripts de l'assistant — module à NOM UNIQUE : un « conftest » homonyme d'un autre dossier masquerait celui-ci dans une session combinée.
Tests boîte noire de l'assistant : conteneurs Compose RÉELS (assistant-service, passerelle, Keycloak, PostgreSQL) et le VRAI Llama local (Ollama sur l'hôte).
Prérequis : `docker compose --profile core up -d` et Ollama démarré avec le modèle `llama3.2:latest`. Les tests qui exigent le modèle sont ignorés (skip explicite) s'il est absent."""
import os
import sys
import time
import uuid
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tests" / "integration" / "auth"))
import kc  # noqa: E402

ASSISTANT = f"http://127.0.0.1:{os.environ.get('ASSISTANT_PORT', '8007')}"
GATEWAY = f"http://127.0.0.1:{os.environ.get('GATEWAY_PORT', '18081')}"




def H(token: str, **extra) -> dict:
    return {"Authorization": f"Bearer {token}", **extra}


def ask(token: str, message: str, conversation_id: str | None = None, wait: float = 240.0, base: str = ASSISTANT) -> dict:
    """Envoie une demande, attend la fin de la tâche asynchrone (démarrage à froid du modèle : jusqu'à ~1 min) et renvoie la tâche terminée."""
    body = {"message": message}
    if conversation_id:
        body["conversation_id"] = conversation_id
    r = httpx.post(f"{base}/v1/assistant/chat", json=body, headers=H(token, **{"Idempotency-Key": uuid.uuid4().hex}), timeout=30)
    assert r.status_code == 202, r.text
    task = r.json()
    deadline = time.time() + wait
    while time.time() < deadline:
        t = httpx.get(f"{base}/v1/assistant/tasks/{task['task_id']}", headers=H(token), timeout=30).json()
        if t["state"] in ("done", "failed", "cancelled"):
            return t
        time.sleep(2)
    raise AssertionError("tâche non terminée à temps")

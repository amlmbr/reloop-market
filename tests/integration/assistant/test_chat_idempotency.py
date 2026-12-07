"""Clé d'idempotence du chat sur le service RÉEL : elle survit à un redémarrage du conteneur (elle est en base) et ne peut pas servir à une
autre demande. Aucun modèle n'est nécessaire : seule la prise en charge de la demande est vérifiée, pas la réponse."""
import subprocess
import time
import uuid

import httpx

from assistant_support import ASSISTANT, H

CONTAINER = "reloop-market-assistant-service-1"


def send(token: str, message: str, key: str, path: str = "assistant") -> httpx.Response:
    return httpx.post(f"{ASSISTANT}/v1/{path}/chat", json={"message": message}, headers={**H(token), "Idempotency-Key": key}, timeout=60)


def restart() -> None:
    r = subprocess.run(["docker", "restart", "-t", "5", CONTAINER], capture_output=True, text=True, timeout=180)
    assert r.returncode == 0, r.stderr
    for _ in range(90):
        try:
            if httpx.get(f"{ASSISTANT}/health/ready", timeout=5).status_code == 200:
                return
        except httpx.HTTPError:
            pass
        time.sleep(2)
    raise AssertionError("assistant-service n'est pas revenu")


def test_a_replayed_chat_key_survives_a_restart(tokens):
    key = f"it-chat-{uuid.uuid4().hex}"
    first = send(tokens["admin"], "Quel est le stock disponible ?", key)
    assert first.status_code == 202, first.text
    restart()
    again = send(tokens["admin"], "Quel est le stock disponible ?", key)
    assert again.status_code == 202, again.text
    assert again.json()["task_id"] == first.json()["task_id"] and again.json()["replayed"] is True

    other = send(tokens["admin"], "Une autre demande", key)
    assert other.status_code == 409 and other.json()["code"] == "IDEMPOTENCY_KEY_REUSED", other.text
    # La même clé chez le client (autre public, autre personne) est indépendante.
    customer = send(tokens["customer"], "Quel est le stock disponible ?", key, "customer-assistant")
    assert customer.status_code == 202 and customer.json()["task_id"] != first.json()["task_id"], customer.text

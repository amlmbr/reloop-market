"""Purge des clés d'idempotence périmées par les trois services Java (tâche planifiée) : vrais services, vrai PostgreSQL."""
import subprocess
import time
import uuid

import pytest
from conftest import q

SERVICES = {"orders-service": "orders", "stock-service": "inventory", "payment-service": "payments"}


@pytest.mark.parametrize("service,schema", SERVICES.items(), ids=SERVICES)
def test_the_scheduled_purge_deletes_expired_keys_and_keeps_the_others(su, service, schema):
    actor = f"test-purge-{uuid.uuid4()}"

    def keys():
        return {r[0] for r in q(su, f"SELECT idem_key FROM {schema}.idempotency_keys WHERE actor = %s", (actor,))}

    for key, delay in (("perimee", "-1 hour"), ("valide", "1 hour")):
        q(su, f"INSERT INTO {schema}.idempotency_keys (scope, actor, idem_key, request_hash, state, expires_at) "
              "VALUES ('test', %s, %s, %s, 'IN_PROGRESS', now() + %s::interval)", (actor, key, "0" * 64, delay))
    try:
        # La première purge a lieu 30 s après le démarrage : redémarrer évite d'attendre le cycle de 10 minutes.
        subprocess.run(["docker", "restart", "-t", "5", f"reloop-market-{service}-1"], check=True, capture_output=True, timeout=120)
        deadline = time.monotonic() + 180
        while "perimee" in keys() and time.monotonic() < deadline:
            time.sleep(3)
        assert keys() == {"valide"}
    finally:
        q(su, f"DELETE FROM {schema}.idempotency_keys WHERE actor = %s", (actor,))

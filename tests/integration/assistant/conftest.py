"""Fixtures des tests boîte noire de l'assistant (pile Compose RÉELLE + vrai Llama local). Les aides partagées vivent dans `assistant_support.py` (nom unique)."""
import importlib.util
import sys
from pathlib import Path

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from assistant_support import ASSISTANT, H, kc  # noqa: E402


# La purge des données de test des services (SKU de l'exécution, stock, commandes…) : sans elle, un produit créé ici reste dans PostgreSQL quand
# un autre dossier supprime sa fiche MongoDB, et la cohérence des bases échoue ensuite.
_spec = importlib.util.spec_from_file_location("services_conftest", Path(__file__).resolve().parents[1] / "services" / "conftest.py")
_services = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_services)


@pytest.fixture(scope="module", autouse=True)
def purge_around():
    _services.purge_test_data()
    yield
    _services.purge_test_data()


@pytest.fixture(scope="module")
def tokens():
    pw = kc.seed_password()
    return {name: kc.login(client, user, pw).access_token for name, client, user in (
        ("admin", "reloop-admin-web", "admin.demo"), ("analyst", "reloop-admin-web", "analyst.demo"), ("logistics", "reloop-admin-web", "logistics.demo"),
        ("sales", "reloop-admin-web", "sales.demo"), ("catalog_manager", "reloop-admin-web", "catalog.demo"), ("customer", "reloop-customer-web", "customer.a"))}


@pytest.fixture(scope="module")
def status(tokens):
    r = httpx.get(f"{ASSISTANT}/v1/assistant/status", headers=H(tokens["admin"]), timeout=30)
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture(scope="module")
def llama_ready(status):
    if not status["local"]["ready"]:
        pytest.skip("Llama local non prêt (Ollama arrêté ou modèle non installé) : tests dépendants du modèle ignorés")

"""Chemin d'import du module de pseudonymisation (sans Spark) et clé d'essai FICTIVE, jamais celle du `.env`."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@pytest.fixture(autouse=True)
def test_key(monkeypatch):
    import pseudonym
    monkeypatch.setenv("PSEUDO_KEY", "cle-d-essai-fictive-0123456789-abcdef")
    monkeypatch.setenv("PSEUDO_KEY_ID", "t1")
    monkeypatch.delenv("PSEUDO_KEY_FILE", raising=False)
    pseudonym._KEY_CACHE.clear()
    yield
    pseudonym._KEY_CACHE.clear()

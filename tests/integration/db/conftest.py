"""Fixtures des tests de bases : connexions PostgreSQL (rôles propriétaires et services) et MongoDB réelles, jamais le superuser pour les tests métier."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "Backend" / "data" / "database"))
sys.path.insert(0, str(ROOT / "Backend" / "data" / "database" / "seeds"))

from common import mongo_client, pg_connect, pg_superuser  # noqa: E402


@pytest.fixture(scope="session")
def su():
    """Superutilisateur : UNIQUEMENT pour inspecter le catalogue système et les vérifications transverses des tests
    (aucun service ne l'utilise)."""
    with pg_superuser() as conn:
        conn.autocommit = True
        yield conn


@pytest.fixture()
def orders_svc():
    c = pg_connect("orders_svc")
    try:
        yield c
    finally:
        c.rollback()  # aucun test ne doit laisser de données (les tests de concurrence nettoient explicitement)
        c.close()


@pytest.fixture()
def inventory_svc():
    c = pg_connect("inventory_svc")
    try:
        yield c
    finally:
        c.rollback()  # aucun test ne doit laisser de données (les tests de concurrence nettoient explicitement)
        c.close()


@pytest.fixture()
def payments_svc():
    c = pg_connect("payments_svc")
    try:
        yield c
    finally:
        c.rollback()  # aucun test ne doit laisser de données (les tests de concurrence nettoient explicitement)
        c.close()


@pytest.fixture()
def orders_owner():
    c = pg_connect("orders_owner")
    try:
        yield c
    finally:
        c.rollback()  # aucun test ne doit laisser de données (les tests de concurrence nettoient explicitement)
        c.close()


@pytest.fixture()
def inventory_owner():
    c = pg_connect("inventory_owner")
    try:
        yield c
    finally:
        c.rollback()  # aucun test ne doit laisser de données (les tests de concurrence nettoient explicitement)
        c.close()


@pytest.fixture()
def payments_owner():
    c = pg_connect("payments_owner")
    try:
        yield c
    finally:
        c.rollback()  # aucun test ne doit laisser de données (les tests de concurrence nettoient explicitement)
        c.close()


@pytest.fixture(scope="session")
def mongo_svc():
    c = mongo_client("catalog_svc")
    yield c["reloop_catalog"]
    c.close()


@pytest.fixture(scope="session")
def mongo_owner():
    c = mongo_client("catalog_owner")
    yield c["reloop_catalog"]
    c.close()

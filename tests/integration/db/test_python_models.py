"""Services Python : les modèles SQLAlchemy (app/models) et les migrations Alembic (alembic/) correspondent à la base réelle.

Deux preuves : sur la base de développement (migrée à l'origine par Flyway) la révision enregistrée est la dernière ; sur une base NEUVE et
jetable, `alembic upgrade head` seul recrée les tables décrites par les modèles."""
import importlib.util
import subprocess
from pathlib import Path

import pytest

from common import pg_superuser

ROOT = Path(__file__).resolve().parents[3]
SERVICES = {"repairs": ROOT / "Backend" / "innovations" / "repairs-service",
            "assistant": ROOT / "Backend" / "innovations" / "assistant-service",
            "analytics": ROOT / "Backend" / "services" / "insights-service"}
TECHNICAL = ("flyway_schema_history", "alembic_version")
FRESH_DB = "reloop_migration_check"


def modelled(schema: str) -> dict[str, dict[str, bool]]:
    """table -> {colonne: nullable}, d'après app/models (chargé par chemin : les trois services ont un paquet `app`)."""
    spec = importlib.util.spec_from_file_location(f"models_{schema}", SERVICES[schema] / "app" / "models" / "__init__.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return {t.name: {c.name: bool(c.nullable) for c in t.columns} for t in module.Base.metadata.tables.values()}


def actual(connection, schema: str) -> dict[str, dict[str, bool]]:
    rows = connection.execute("""SELECT c.table_name, c.column_name, c.is_nullable = 'YES' FROM information_schema.columns c
                                 JOIN information_schema.tables t USING (table_schema, table_name)
                                 WHERE c.table_schema = %s AND t.table_type = 'BASE TABLE' AND NOT c.table_name = ANY(%s)""",
                              (schema, list(TECHNICAL))).fetchall()
    out: dict[str, dict[str, bool]] = {}
    for table, column, nullable in rows:
        out.setdefault(table, {})[column] = nullable
    return out


def head(schema: str) -> str:
    return max(p.name[:4] for p in (SERVICES[schema] / "alembic" / "versions").glob("[0-9]*.py"))


@pytest.mark.parametrize("schema", sorted(SERVICES))
def test_models_match_the_development_database_at_head(schema):
    with pg_superuser() as c:
        assert c.execute(f"SELECT version_num FROM {schema}.alembic_version").fetchall() == [(head(schema),)]
        assert actual(c, schema) == modelled(schema)


@pytest.fixture(scope="module")
def fresh_database():
    with pg_superuser(autocommit=True) as c:
        c.execute(f"DROP DATABASE IF EXISTS {FRESH_DB}")
        c.execute(f"CREATE DATABASE {FRESH_DB}")
    try:
        with pg_superuser(FRESH_DB, autocommit=True) as c:
            for schema in SERVICES:
                c.execute(f"CREATE SCHEMA {schema} AUTHORIZATION {schema}_owner")
        yield FRESH_DB
    finally:
        with pg_superuser(autocommit=True) as c:
            c.execute(f"DROP DATABASE IF EXISTS {FRESH_DB} WITH (FORCE)")


@pytest.mark.parametrize("schema", sorted(SERVICES))
def test_alembic_alone_builds_a_new_database(schema, fresh_database):
    command = ["docker", "compose", "--profile", "core", "run", "--rm", "--no-deps", "-e", f"MIGRATION_DB={fresh_database}", f"migrate-{schema}"]
    first = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, encoding="utf-8", timeout=300)
    assert first.returncode == 0, first.stderr[-1500:]
    again = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, encoding="utf-8", timeout=300)
    assert again.returncode == 0, again.stderr[-1500:]                      # rejouable sans effet
    with pg_superuser(fresh_database) as c:
        assert c.execute(f"SELECT version_num FROM {schema}.alembic_version").fetchall() == [(head(schema),)]
        assert actual(c, schema) == modelled(schema)

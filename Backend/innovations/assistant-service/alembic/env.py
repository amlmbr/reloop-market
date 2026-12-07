"""Migrations du schéma `assistant`, exécutées par le job Compose `migrate-assistant` avec le rôle PROPRIÉTAIRE (jamais le rôle de service)."""
import os

from alembic import context
from sqlalchemy import URL, create_engine, pool

from app.models import Base

SCHEMA = "assistant"

url = URL.create("postgresql+psycopg", username=os.environ.get("MIGRATION_USER", "assistant_owner"), password=os.environ["MIGRATION_PASSWORD"],
                 host=os.environ.get("MIGRATION_HOST", "127.0.0.1"), port=int(os.environ.get("MIGRATION_PORT", "55432")),
                 database=os.environ.get("MIGRATION_DB", "reloop"))
engine = create_engine(url, poolclass=pool.NullPool, connect_args={"options": f"-c search_path={SCHEMA}"})

with engine.connect() as connection:
    context.configure(connection=connection, target_metadata=Base.metadata, version_table_schema=SCHEMA, include_schemas=True,
                      include_name=lambda name, kind, parent: kind != "schema" or name == SCHEMA)
    with context.begin_transaction():
        context.run_migrations()

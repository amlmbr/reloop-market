"""Applique le SQL d'une révision ; sur une base migrée par Flyway avant le passage à Alembic, une version déjà appliquée est ignorée."""
from pathlib import Path

from alembic import op
from sqlalchemy import text


def apply(filename: str, flyway_version: str | None = None) -> None:
    bind = op.get_bind()
    if flyway_version and bind.execute(text("SELECT to_regclass('flyway_schema_history') IS NOT NULL")).scalar():
        if bind.execute(text("SELECT 1 FROM flyway_schema_history WHERE version = :v AND success"), {"v": flyway_version}).first():
            return
    sql = (Path(__file__).parent / "sql" / filename).read_text(encoding="utf-8-sig")
    bind.exec_driver_sql(sql, execution_options={"no_parameters": True})

"""analytics schema (SQL repris tel quel de la migration Flyway V1)."""
from migration_sql import apply

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    apply("V1__analytics_schema.sql", flyway_version="1")


def downgrade() -> None:
    raise NotImplementedError("pas de retour arrière : restaurer une sauvegarde")

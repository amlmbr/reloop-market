"""repair needs and planning (SQL repris tel quel de la migration Flyway V3)."""
from migration_sql import apply

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    apply("V3__repair_needs_and_planning.sql", flyway_version="3")


def downgrade() -> None:
    raise NotImplementedError("pas de retour arrière : restaurer une sauvegarde")

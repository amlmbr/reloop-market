"""dernier état connu des entrepôts (SQL repris tel quel de la migration Flyway V7)."""
from migration_sql import apply

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    apply("V7__warehouse_status.sql", flyway_version="7")


def downgrade() -> None:
    raise NotImplementedError("pas de retour arrière : restaurer une sauvegarde")

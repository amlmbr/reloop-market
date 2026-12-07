"""phase2 assistants automations (SQL repris tel quel de la migration Flyway V2)."""
from migration_sql import apply

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    apply("V2__phase2_assistants_automations.sql", flyway_version="2")


def downgrade() -> None:
    raise NotImplementedError("pas de retour arrière : restaurer une sauvegarde")

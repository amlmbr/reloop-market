"""alert incidents and notifications (SQL repris tel quel de la migration Flyway V4)."""
from migration_sql import apply

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    apply("V4__alert_incidents_and_notifications.sql", flyway_version="4")


def downgrade() -> None:
    raise NotImplementedError("pas de retour arrière : restaurer une sauvegarde")

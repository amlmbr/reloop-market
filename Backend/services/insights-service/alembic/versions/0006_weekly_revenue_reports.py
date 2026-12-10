"""rapport hebdomadaire du chiffre d'affaires (SQL repris tel quel de la migration Flyway V6)."""
from migration_sql import apply

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    apply("V6__weekly_revenue_reports.sql", flyway_version="6")


def downgrade() -> None:
    raise NotImplementedError("pas de retour arrière : restaurer une sauvegarde")

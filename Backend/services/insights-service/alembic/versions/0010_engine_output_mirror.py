"""trace complète de chaque moteur d'alerte dans alerts_shadow (SQL repris tel quel de la migration Flyway V10)."""
from migration_sql import apply

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    apply("V10__engine_output_mirror.sql", flyway_version="10")


def downgrade() -> None:
    raise NotImplementedError("pas de retour arrière : restaurer une sauvegarde")

"""propriété d'une règle d'alerte par moteur et mode shadow (SQL repris tel quel de la migration Flyway V5)."""
from migration_sql import apply

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    apply("V5__alert_rule_engines_and_shadow.sql", flyway_version="5")


def downgrade() -> None:
    raise NotImplementedError("pas de retour arrière : restaurer une sauvegarde")

"""propriétaire explicite de chaque règle d'alerte et garde de bascule (SQL repris tel quel de la migration Flyway V8)."""
from migration_sql import apply

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    apply("V8__rule_ownership.sql", flyway_version="8")


def downgrade() -> None:
    raise NotImplementedError("pas de retour arrière : restaurer une sauvegarde")

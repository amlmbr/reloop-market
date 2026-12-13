"""alerte « panier abandonné » : types d'alerte élargis, règle et propriétaire (SQL repris tel quel de la migration Flyway V9)."""
from migration_sql import apply

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    apply("V9__cart_abandoned_alert.sql", flyway_version="9")


def downgrade() -> None:
    raise NotImplementedError("pas de retour arrière : restaurer une sauvegarde")

"""bail des demandes, e-mails avec état « envoi en cours », publication Delta par cible (SQL repris tel quel de la migration V11)."""
from migration_sql import apply

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    apply("V11__report_reliability.sql", flyway_version="11")


def downgrade() -> None:
    raise NotImplementedError("pas de retour arrière : restaurer une sauvegarde")

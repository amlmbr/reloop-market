"""chat submissions : clé d'idempotence du chat persistée."""
from migration_sql import apply

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    apply("0004_chat_submissions.sql")


def downgrade() -> None:
    raise NotImplementedError("pas de retour arrière : restaurer une sauvegarde")

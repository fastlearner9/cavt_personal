"""Add pg_trgm support for chunk retrieval."""

from alembic import op


revision = "7ad3c4e91f26"
down_revision = "f4a9b17c2d80"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS ix_chunks_normalized_search_text_trgm
        ON chunks USING gin (
            (COALESCE(normalized_search_text, normalized_text)) gin_trgm_ops
        )
        """
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_chunks_normalized_search_text_trgm")
    op.execute("DROP EXTENSION IF EXISTS pg_trgm")

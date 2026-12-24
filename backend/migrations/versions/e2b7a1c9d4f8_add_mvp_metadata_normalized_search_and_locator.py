"""add MVP metadata, normalized search, and locator

Revision ID: e2b7a1c9d4f8
Revises: e46ab9130d7c
"""
from alembic import op
import sqlalchemy as sa


revision = "e2b7a1c9d4f8"
down_revision = "e46ab9130d7c"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("documents", sa.Column("reply_required", sa.Boolean(), server_default=sa.text("false"), nullable=False))
    op.add_column("documents", sa.Column("replied_by_id", sa.Integer(), nullable=True))
    op.create_foreign_key(
        "fk_documents_replied_by_id_documents",
        "documents",
        "documents",
        ["replied_by_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.add_column("chunks", sa.Column("locator", sa.String(length=1024), nullable=True))
    op.add_column("chunks", sa.Column("normalized_search_text", sa.Text(), nullable=True))
    op.add_column("document_pages", sa.Column("ocr_confidence", sa.Float(), nullable=True))
    op.execute(
        """
        UPDATE chunks
        SET normalized_search_text = normalized_text
        WHERE normalized_search_text IS NULL
        """
    )


def downgrade() -> None:
    op.drop_column("document_pages", "ocr_confidence")
    op.drop_column("chunks", "normalized_search_text")
    op.drop_column("chunks", "locator")
    op.drop_constraint(
        "fk_documents_replied_by_id_documents",
        "documents",
        type_="foreignkey",
    )
    op.drop_column("documents", "replied_by_id")
    op.drop_column("documents", "reply_required")

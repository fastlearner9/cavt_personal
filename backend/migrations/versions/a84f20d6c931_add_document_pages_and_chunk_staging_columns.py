"""add document pages and chunk staging columns

Revision ID: a84f20d6c931
Revises: 9b61d47a2c83
Create Date: 2026-12-23 17:29:44.021000

"""
from typing import Sequence, Union

from alembic import op
import pgvector.sqlalchemy.vector
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "a84f20d6c931"
down_revision: Union[str, Sequence[str], None] = "9b61d47a2c83"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "document_pages",
        sa.Column("document_id", sa.Integer(), nullable=False),
        sa.Column("page_number", sa.Integer(), nullable=False),
        sa.Column("original_text", sa.Text(), nullable=False),
        sa.Column("weak_ocr", sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["documents.id"],
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("document_id", "page_number"),
    )
    op.add_column(
        "chunks",
        sa.Column("embedding_model", sa.String(), nullable=True),
    )
    op.add_column(
        "chunks",
        sa.Column("weak_ocr", sa.Boolean(), nullable=True),
    )
    op.add_column(
        "chunks",
        sa.Column(
            "embedding_384",
            pgvector.sqlalchemy.vector.VECTOR(dim=384),
            nullable=True,
        ),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("chunks", "embedding_384")
    op.drop_column("chunks", "weak_ocr")
    op.drop_column("chunks", "embedding_model")
    op.drop_table("document_pages")

"""add ingestion identity, status, and embedding support

Revision ID: c31a7e4d9b20
Revises: a84f20d6c931
Create Date: 2026-12-24 13:06:00.000000

"""
from typing import Sequence, Union

from alembic import op
import pgvector.sqlalchemy.vector
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "c31a7e4d9b20"
down_revision: Union[str, Sequence[str], None] = "a84f20d6c931"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "documents",
        sa.Column("source_record_id", sa.String(length=255), nullable=True),
    )
    op.add_column(
        "documents",
        sa.Column("ingestion_status", sa.String(length=20), nullable=True),
    )
    op.add_column(
        "documents",
        sa.Column("ingestion_warnings", sa.JSON(), nullable=True),
    )
    op.create_unique_constraint(
        "uq_documents_source_record_version",
        "documents",
        ["source", "source_record_id", "version"],
    )
    op.create_check_constraint(
        "ck_documents_ingestion_status",
        "documents",
        "ingestion_status IS NULL OR ingestion_status IN "
        "('success', 'partial', 'failed')",
    )
    op.create_check_constraint(
        "ck_documents_ingestion_identity",
        "documents",
        "ingestion_status IS NULL OR "
        "(source IS NOT NULL AND source_record_id IS NOT NULL)",
    )
    op.alter_column(
        "chunks",
        "embedding",
        existing_type=pgvector.sqlalchemy.vector.VECTOR(dim=1024),
        nullable=True,
    )
    op.create_check_constraint(
        "ck_chunks_has_embedding",
        "chunks",
        "embedding IS NOT NULL OR embedding_384 IS NOT NULL",
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.alter_column(
        "chunks",
        "embedding",
        existing_type=pgvector.sqlalchemy.vector.VECTOR(dim=1024),
        nullable=False,
    )
    op.drop_constraint("ck_chunks_has_embedding", "chunks", type_="check")
    op.drop_constraint(
        "ck_documents_ingestion_identity",
        "documents",
        type_="check",
    )
    op.drop_constraint(
        "ck_documents_ingestion_status",
        "documents",
        type_="check",
    )
    op.drop_constraint(
        "uq_documents_source_record_version",
        "documents",
        type_="unique",
    )
    op.drop_column("documents", "ingestion_warnings")
    op.drop_column("documents", "ingestion_status")
    op.drop_column("documents", "source_record_id")

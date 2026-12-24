"""add document metadata and role ACL

Revision ID: 9b61d47a2c83
Revises: 7f31a9c2d6e4
Create Date: 2026-12-23 17:11:10.460606

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "9b61d47a2c83"
down_revision: Union[str, Sequence[str], None] = "7f31a9c2d6e4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("documents", sa.Column("source", sa.String(length=100)))
    op.add_column("documents", sa.Column("reference", sa.String(length=255)))
    op.add_column("documents", sa.Column("family", sa.String(length=255)))
    op.add_column("documents", sa.Column("language", sa.String(length=35)))
    op.add_column("documents", sa.Column("status", sa.String(length=50)))
    op.add_column("documents", sa.Column("date", sa.Date()))
    op.add_column("documents", sa.Column("kind", sa.String(length=100)))
    op.add_column(
        "documents",
        sa.Column("supersedes_document_id", sa.Integer(), nullable=True),
    )
    op.add_column("documents", sa.Column("due_date", sa.Date()))
    op.add_column("documents", sa.Column("partner", sa.String(length=150)))
    op.add_column("documents", sa.Column("file_path", sa.Text()))
    op.add_column("documents", sa.Column("content_hash", sa.String(length=128)))
    op.create_foreign_key(
        "fk_documents_supersedes_document_id_documents",
        "documents",
        "documents",
        ["supersedes_document_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_check_constraint(
        "ck_documents_supersedes_not_self",
        "documents",
        "supersedes_document_id IS NULL OR supersedes_document_id <> id",
    )
    op.create_table(
        "document_role_acl",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("document_id", sa.Integer(), nullable=False),
        sa.Column("role_id", sa.Integer(), nullable=False),
        sa.Column("permission", sa.String(length=10), nullable=False),
        sa.CheckConstraint(
            "permission IN ('read', 'write')",
            name="ck_document_role_acl_permission",
        ),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["documents.id"],
            name="fk_document_role_acl_document_id_documents",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["role_id"],
            ["roles.id"],
            name="fk_document_role_acl_role_id_roles",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "document_id",
            "role_id",
            name="uq_document_role_acl_document_role",
        ),
    )
    op.create_index(
        "ix_document_role_acl_role_id",
        "document_role_acl",
        ["role_id"],
        unique=False,
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("ix_document_role_acl_role_id", table_name="document_role_acl")
    op.drop_table("document_role_acl")
    op.drop_constraint(
        "ck_documents_supersedes_not_self",
        "documents",
        type_="check",
    )
    op.drop_constraint(
        "fk_documents_supersedes_document_id_documents",
        "documents",
        type_="foreignkey",
    )
    op.drop_column("documents", "content_hash")
    op.drop_column("documents", "file_path")
    op.drop_column("documents", "partner")
    op.drop_column("documents", "due_date")
    op.drop_column("documents", "supersedes_document_id")
    op.drop_column("documents", "kind")
    op.drop_column("documents", "date")
    op.drop_column("documents", "status")
    op.drop_column("documents", "language")
    op.drop_column("documents", "family")
    op.drop_column("documents", "reference")
    op.drop_column("documents", "source")

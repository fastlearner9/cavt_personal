"""Add OCR provider provenance to document pages."""

from alembic import op
import sqlalchemy as sa


revision = "f4a9b17c2d80"
down_revision = "e2b7a1c9d4f8"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "document_pages",
        sa.Column("ocr_provider", sa.String(length=40), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("document_pages", "ocr_provider")

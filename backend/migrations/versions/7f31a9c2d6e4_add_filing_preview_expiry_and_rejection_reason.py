"""add filing preview expiry and rejection reason

Revision ID: 7f31a9c2d6e4
Revises: 3926584c0625
Create Date: 2026-12-23 16:56:56.902769

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "7f31a9c2d6e4"
down_revision: Union[str, Sequence[str], None] = "3926584c0625"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "filing_previews",
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.execute(
        """
        UPDATE filing_previews
        SET expires_at = created_at + INTERVAL '24 hours'
        WHERE expires_at IS NULL
        """
    )
    op.alter_column(
        "filing_previews",
        "expires_at",
        existing_type=sa.DateTime(timezone=True),
        nullable=False,
    )
    op.add_column(
        "filing_previews",
        sa.Column("rejection_reason", sa.Text(), nullable=True),
    )
    op.drop_constraint(
        "ck_filing_previews_status",
        "filing_previews",
        type_="check",
    )
    op.create_check_constraint(
        "ck_filing_previews_status",
        "filing_previews",
        "status IN ('pending', 'approved', 'rejected', 'withdrawn', 'expired')",
    )


def downgrade() -> None:
    """Downgrade schema without silently discarding workflow data."""
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (
                SELECT 1
                FROM filing_previews
                WHERE status = 'expired' OR rejection_reason IS NOT NULL
            ) THEN
                RAISE EXCEPTION
                    'Cannot downgrade: filing previews contain expired states '
                    'or rejection reasons';
            END IF;
        END
        $$
        """
    )
    op.drop_constraint(
        "ck_filing_previews_status",
        "filing_previews",
        type_="check",
    )
    op.create_check_constraint(
        "ck_filing_previews_status",
        "filing_previews",
        "status IN ('pending', 'approved', 'rejected', 'withdrawn')",
    )
    op.drop_column("filing_previews", "rejection_reason")
    op.drop_column("filing_previews", "expires_at")

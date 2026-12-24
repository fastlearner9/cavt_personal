"""add document closed by metadata

Revision ID: e46ab9130d7c
Revises: c31a7e4d9b20
Create Date: 2026-12-24 13:18:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "e46ab9130d7c"
down_revision: Union[str, Sequence[str], None] = "c31a7e4d9b20"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "documents",
        sa.Column("closed_by", sa.String(length=255), nullable=True),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("documents", "closed_by")

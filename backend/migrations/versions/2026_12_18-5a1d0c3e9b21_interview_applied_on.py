"""interview applied_on date

Revision ID: 5a1d0c3e9b21
Revises: 1367c8b6206c
Create Date: 2026-12-18 10:00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "5a1d0c3e9b21"
down_revision: str | Sequence[str] | None = "1367c8b6206c"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("interviews", sa.Column("applied_on", sa.Date(), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("interviews", "applied_on")

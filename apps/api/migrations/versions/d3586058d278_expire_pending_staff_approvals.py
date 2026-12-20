"""Expire pending staff approvals.

Revision ID: d3586058d278
Revises: 9b0073564cc3
Create Date: 2026-12-20 18:48:47.900302

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "d3586058d278"
down_revision: str | Sequence[str] | None = "9b0073564cc3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Give existing approvals 14 days from the upgrade."""
    op.add_column(
        "pending_staff",
        sa.Column(
            "expires",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now() + interval '336 hours'"),
        ),
    )
    op.alter_column("pending_staff", "expires", server_default=None)


def downgrade() -> None:
    """Remove the approval deadline."""
    op.drop_column("pending_staff", "expires")

"""Staff allowlist and active cycle.

Revision ID: 9b0073564cc3
Revises: 00cab23f2cd0
Create Date: 2026-12-20 01:13:19.449378

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "9b0073564cc3"
down_revision: str | Sequence[str] | None = "00cab23f2cd0"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "pending_staff",
        sa.Column("email", sa.String(), nullable=False),
        sa.Column("role", sa.String(), nullable=False),
        sa.CheckConstraint("role in ('Chief','Interviewer')"),
        sa.PrimaryKeyConstraint("email"),
    )
    op.execute("""
        INSERT INTO pending_staff (email, role)
        SELECT email, role FROM credentials
        WHERE kind = 'invite' AND expires > now()
        AND NOT EXISTS (SELECT 1 FROM accounts WHERE accounts.email = credentials.email)
    """)
    op.execute("DELETE FROM credentials WHERE kind = 'invite'")
    op.alter_column(
        "credentials", "account_id", existing_type=sa.UUID(), nullable=False
    )
    op.drop_column("credentials", "email")
    op.drop_column("credentials", "role")
    op.add_column(
        "cycles",
        sa.Column(
            "active", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
    )
    op.execute("""
        UPDATE cycles SET active = true
        WHERE id = (SELECT id FROM cycles ORDER BY created_at DESC, id DESC LIMIT 1)
    """)
    op.create_index(
        "one_active_cycle",
        "cycles",
        ["active"],
        unique=True,
        postgresql_where=sa.text("active"),
    )
    op.drop_column("oauth_attempts", "invite")


def downgrade() -> None:
    """Downgrade schema."""
    op.add_column(
        "oauth_attempts",
        sa.Column("invite", sa.VARCHAR(), autoincrement=False, nullable=True),
    )
    op.drop_index(
        "one_active_cycle", table_name="cycles", postgresql_where=sa.text("active")
    )
    op.drop_column("cycles", "active")
    op.add_column(
        "credentials",
        sa.Column("role", sa.VARCHAR(), autoincrement=False, nullable=True),
    )
    op.add_column(
        "credentials",
        sa.Column("email", sa.VARCHAR(), autoincrement=False, nullable=True),
    )
    op.alter_column("credentials", "account_id", existing_type=sa.UUID(), nullable=True)
    # Old enrollment secrets cannot be recovered from allowlist entries.
    if op.get_bind().scalar(sa.text("SELECT EXISTS (SELECT FROM pending_staff)")):
        raise RuntimeError("Resolve pending staff before downgrading")
    op.drop_table("pending_staff")

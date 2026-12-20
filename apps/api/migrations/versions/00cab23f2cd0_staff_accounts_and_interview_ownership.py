"""staff accounts and interview ownership

Revision ID: 00cab23f2cd0
Revises: 42c9c11617ce
Create Date: 2026-12-19 23:43:08.953632

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "00cab23f2cd0"
down_revision: Union[str, Sequence[str], None] = "42c9c11617ce"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    if op.get_bind().scalar(sa.text("SELECT EXISTS (SELECT FROM interview_sessions)")):
        raise RuntimeError("Existing interviews need owners before migration")
    op.create_table(
        "accounts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("email", sa.String(), nullable=False),
        sa.Column("subject", sa.String(), nullable=False),
        sa.Column("role", sa.String(), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.CheckConstraint("role in ('Chief','Interviewer')"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("email"),
        sa.UniqueConstraint("subject"),
    )
    op.create_table(
        "oauth_attempts",
        sa.Column("state", sa.String(), nullable=False),
        sa.Column("browser", sa.String(), nullable=False),
        sa.Column("nonce", sa.String(), nullable=False),
        sa.Column("verifier", sa.String(), nullable=False),
        sa.Column("invite", sa.String(), nullable=True),
        sa.Column("expires", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("state"),
    )
    op.create_table(
        "credentials",
        sa.Column("digest", sa.String(), nullable=False),
        sa.Column("kind", sa.String(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=True),
        sa.Column("email", sa.String(), nullable=True),
        sa.Column("role", sa.String(), nullable=True),
        sa.Column("expires", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["account_id"],
            ["accounts.id"],
        ),
        sa.PrimaryKeyConstraint("digest"),
    )
    op.add_column(
        "interview_sessions", sa.Column("interviewer_id", sa.Uuid(), nullable=False)
    )
    op.create_foreign_key(
        "fk_interview_sessions_account",
        "interview_sessions",
        "accounts",
        ["interviewer_id"],
        ["id"],
    )
    op.add_column("session_events", sa.Column("actor_id", sa.Uuid(), nullable=False))
    op.create_foreign_key(
        "fk_session_events_account", "session_events", "accounts", ["actor_id"], ["id"]
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint(
        "fk_session_events_account", "session_events", type_="foreignkey"
    )
    op.drop_column("session_events", "actor_id")
    op.drop_constraint(
        "fk_interview_sessions_account", "interview_sessions", type_="foreignkey"
    )
    op.drop_column("interview_sessions", "interviewer_id")
    op.drop_table("credentials")
    op.drop_table("oauth_attempts")
    op.drop_table("accounts")

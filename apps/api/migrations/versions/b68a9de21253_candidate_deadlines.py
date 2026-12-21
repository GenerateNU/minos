"""Expire candidate links and give each browser its own deadline."""

import sqlalchemy as sa
from alembic import op

revision = "b68a9de21253"
down_revision = "71b5e520ac94"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Invalidate old credentials whose issue time is unknown."""
    op.execute(
        "UPDATE interview_sessions SET candidate_link_digest = NULL "
        "WHERE candidate_link_digest IS NOT NULL"
    )
    op.drop_column("interview_sessions", "candidate_cookie_digest")
    op.add_column(
        "interview_sessions",
        sa.Column("candidate_link_expires", sa.DateTime(timezone=True)),
    )
    op.create_table(
        "candidate_grants",
        sa.Column(
            "session_id",
            sa.Uuid(),
            sa.ForeignKey("interview_sessions.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("digest", sa.String(), primary_key=True),
        sa.Column("expires", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    """Keep interviews and saved work without reviving expired links."""
    op.execute(
        "UPDATE interview_sessions SET candidate_link_digest = NULL "
        "WHERE candidate_link_digest IS NOT NULL"
    )
    op.drop_table("candidate_grants")
    op.drop_column("interview_sessions", "candidate_link_expires")
    op.add_column(
        "interview_sessions", sa.Column("candidate_cookie_digest", sa.String())
    )

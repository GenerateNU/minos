"""Store candidate access and live work with each interview."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "71b5e520ac94"
down_revision = "d3586058d278"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Leave existing interviews without links or saved rooms."""
    op.add_column("interview_sessions", sa.Column("candidate_link_digest", sa.String()))
    op.add_column(
        "interview_sessions", sa.Column("candidate_cookie_digest", sa.String())
    )
    op.create_table(
        "live_rooms",
        sa.Column(
            "session_id",
            sa.Uuid(),
            sa.ForeignKey("interview_sessions.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("section_id", sa.String(), primary_key=True),
        # A board uses -1. Code uses the original material position.
        sa.Column("material_index", sa.Integer(), primary_key=True),
        sa.Column("content", JSONB(), nullable=False),
        sa.CheckConstraint(
            "(material_index = -1 AND jsonb_typeof(content) = 'array') OR "
            "(material_index >= 0 AND jsonb_typeof(content) = 'string')",
            name="live_room_content",
        ),
    )


def downgrade() -> None:
    """Remove saved work and invalidate all candidate access."""
    op.drop_table("live_rooms")
    op.drop_column("interview_sessions", "candidate_cookie_digest")
    op.drop_column("interview_sessions", "candidate_link_digest")

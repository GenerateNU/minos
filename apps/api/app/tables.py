"""Database tables. Alembic builds migrations from these."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Identity,
    Index,
    Integer,
    String,
    false,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class TemplateRecord(Base):
    """One imported template version. See spec 01, "Where templates live"."""

    __tablename__ = "templates"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    version: Mapped[int] = mapped_column(Integer, primary_key=True)
    content: Mapped[dict[str, Any]] = mapped_column(JSONB)
    imported_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class CycleRecord(Base):
    """An interview cycle, for example Spring 2027. Holds no candidate data."""

    __tablename__ = "cycles"
    __table_args__ = (
        Index(
            "one_active_cycle", "active", unique=True, postgresql_where=text("active")
        ),
    )
    active: Mapped[bool] = mapped_column(server_default=false())

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String, unique=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


# Candidate data lives only in interview_sessions and the tables below it, which
# all point at the session with ON DELETE CASCADE (spec 06). Deleting a cycle's
# sessions deletes all of it, and tests check every table.


class InterviewSessionRecord(Base):
    """One interview of one candidate, with its template snapshot."""

    __tablename__ = "interview_sessions"
    interviewer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("accounts.id"))
    __table_args__ = (
        ForeignKeyConstraint(
            ["template_id", "template_version"],
            ["templates.id", "templates.version"],
            ondelete="RESTRICT",
        ),
        CheckConstraint("status IN ('in_progress', 'submitted')", name="status"),
        CheckConstraint(
            "decision IS NULL OR decision IN ('strong', 'maybe', 'not_yet')",
            name="decision",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    cycle_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("cycles.id", ondelete="RESTRICT"), index=True
    )
    template_id: Mapped[str] = mapped_column(String)
    template_version: Mapped[int] = mapped_column(Integer)
    template_snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB)
    format: Mapped[str] = mapped_column(String)
    candidate_link_digest: Mapped[str | None] = mapped_column(String)
    candidate_link_expires: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )
    candidate_name: Mapped[str] = mapped_column(String)
    candidate_email: Mapped[str | None] = mapped_column(String)
    recording_url: Mapped[str | None] = mapped_column(String)
    # Empty on wrap up, after the last part.
    current_section_id: Mapped[str | None] = mapped_column(String)
    strengths: Mapped[str] = mapped_column(String, default="")
    status: Mapped[str] = mapped_column(String, default="in_progress")
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decision: Mapped[str | None] = mapped_column(String)
    decision_rationale: Mapped[str | None] = mapped_column(String)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


def session_id_column() -> Mapped[uuid.UUID]:
    """The link from a candidate data table to its session.

    Returns:
        A primary key column that is deleted with the session.
    """
    return mapped_column(
        ForeignKey("interview_sessions.id", ondelete="CASCADE"), primary_key=True
    )


class ScoreRecord(Base):
    """A criterion's level and evidence. The level is empty until picked."""

    __tablename__ = "scores"

    session_id: Mapped[uuid.UUID] = session_id_column()
    criterion_id: Mapped[str] = mapped_column(String, primary_key=True)
    level: Mapped[int | None] = mapped_column(Integer)
    evidence: Mapped[str] = mapped_column(String, default="")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class RedFlagRecord(Base):
    """A raised red flag. Lowering it deletes the row; events keep history."""

    __tablename__ = "session_red_flags"

    session_id: Mapped[uuid.UUID] = session_id_column()
    red_flag_id: Mapped[str] = mapped_column(String, primary_key=True)
    note: Mapped[str] = mapped_column(String, default="")
    raised_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class SectionNoteRecord(Base):
    """The interviewer's private notes on one part."""

    __tablename__ = "section_notes"

    session_id: Mapped[uuid.UUID] = session_id_column()
    section_id: Mapped[str] = mapped_column(String, primary_key=True)
    text: Mapped[str] = mapped_column(String)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class HintUsedRecord(Base):
    """A hint the interviewer marked as given."""

    __tablename__ = "hints_used"

    session_id: Mapped[uuid.UUID] = session_id_column()
    section_id: Mapped[str] = mapped_column(String, primary_key=True)
    hint_index: Mapped[int] = mapped_column(Integer, primary_key=True)
    used_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class EventRecord(Base):
    """Something that happened in a session. Data holds ids and numbers only."""

    __tablename__ = "session_events"
    actor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("accounts.id"))

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    session_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("interview_sessions.id", ondelete="CASCADE"), index=True
    )
    type: Mapped[str] = mapped_column(String)
    section_id: Mapped[str | None] = mapped_column(String)
    data: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Account(Base):
    __tablename__ = "accounts"
    __table_args__ = (CheckConstraint("role in ('Chief','Interviewer')"),)
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(unique=True)
    subject: Mapped[str] = mapped_column(unique=True)
    role: Mapped[str]
    active: Mapped[bool] = mapped_column(default=True)


class PendingStaff(Base):
    __tablename__ = "pending_staff"
    __table_args__ = (CheckConstraint("role in ('Chief','Interviewer')"),)
    email: Mapped[str] = mapped_column(primary_key=True)
    role: Mapped[str]
    expires: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Credential(Base):
    __tablename__ = "credentials"
    digest: Mapped[str] = mapped_column(primary_key=True)
    kind: Mapped[str]
    account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("accounts.id"))
    expires: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Attempt(Base):
    __tablename__ = "oauth_attempts"
    state: Mapped[str] = mapped_column(primary_key=True)
    browser: Mapped[str]
    nonce: Mapped[str]
    verifier: Mapped[str]
    expires: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class LiveRoom(Base):
    """One board (-1) or code material per part of an interview."""

    __tablename__ = "live_rooms"
    __table_args__ = (
        CheckConstraint(
            "(material_index = -1 AND jsonb_typeof(content) = 'array') OR "
            "(material_index >= 0 AND jsonb_typeof(content) = 'string')",
            name="live_room_content",
        ),
    )

    session_id: Mapped[uuid.UUID] = session_id_column()
    section_id: Mapped[str] = mapped_column(String, primary_key=True)
    material_index: Mapped[int] = mapped_column(Integer, primary_key=True)
    content: Mapped[list[dict[str, Any]] | str] = mapped_column(JSONB)


class CandidateGrant(Base):
    """One independently expiring candidate browser cookie."""

    __tablename__ = "candidate_grants"

    session_id: Mapped[uuid.UUID] = session_id_column()
    digest: Mapped[str] = mapped_column(String, primary_key=True)
    expires: Mapped[datetime] = mapped_column(DateTime(timezone=True))

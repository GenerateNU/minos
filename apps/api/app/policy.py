"""Staff access rules shared by all API routes."""

import os
import uuid
from datetime import datetime, timedelta
from hashlib import sha256
from typing import Annotated

from fastapi import Depends, HTTPException, Request
from sqlalchemy import ColumnElement, delete, select, text
from sqlalchemy.orm import Session
from starlette.requests import HTTPConnection

from app.clock import now
from app.db import get_db
from app.tables import (
    Account,
    CandidateGrant,
    Credential,
    EventRecord,
    InterviewSessionRecord,
)

Db = Annotated[Session, Depends(get_db)]
Now = Annotated[datetime, Depends(now)]


def origin() -> str:
    return os.environ["APP_ORIGIN"]


def digest(value: str) -> str:
    return sha256(value.encode()).hexdigest()


def write_origin(request: HTTPConnection) -> None:
    if (
        request.scope.get("method") not in {"GET", "HEAD"}
        and request.headers.get("origin") != origin()
    ):
        raise HTTPException(403, "Invalid origin")


def serialize(db: Session) -> None:
    # Staff membership changes are rare. Take the same lock before counting
    # Chiefs, replacing links or enrolling accounts, even on an empty database.
    db.execute(text("SELECT pg_advisory_xact_lock(731009)"))


def current(request: HTTPConnection, db: Db, at: Now) -> Account:
    account = db.scalar(
        select(Account)
        .join(Credential)
        .where(
            Credential.digest == digest(request.cookies.get("minos", "")),
            Credential.kind == "session",
            Credential.expires > at,
            Account.active,
        )
    )
    if account is None:
        raise HTTPException(401, "Sign in required")
    db.info["actor"] = account
    return account


User = Annotated[Account, Depends(current)]


def chief(user: User) -> None:
    if user.role != "Chief":
        raise HTTPException(403, "Chief required")


def staff_change(db: Db, user: User) -> None:
    serialize(db)
    db.refresh(user)
    if not user.active:
        raise HTTPException(401, "Sign in required")
    chief(user)


def can_remove(db: Session, target: Account) -> None:
    if (
        target.active
        and target.role == "Chief"
        and not db.scalar(
            select(Account).where(
                Account.active, Account.role == "Chief", Account.id != target.id
            )
        )
    ):
        raise HTTPException(409, "Keep at least one active Chief")


def fallback_role(target: Account, *, server: bool) -> None:
    if not target.active or target.role != ("Chief" if server else "Interviewer"):
        raise HTTPException(403, "Unavailable for this account")


def overview_filter(user: Account) -> ColumnElement[bool]:
    from app.tables import CycleRecord

    if user.role == "Chief":
        return InterviewSessionRecord.cycle_id.in_(
            select(CycleRecord.id).where(CycleRecord.active)
        )
    return InterviewSessionRecord.interviewer_id == user.id


def session_access(request: Request, db: Db, user: User) -> None:
    if "session_id" not in request.path_params:
        return
    try:
        sid = uuid.UUID(request.path_params["session_id"])
    except ValueError:
        raise HTTPException(404, "No such session") from None
    item = db.get(InterviewSessionRecord, sid)
    if not item or (item.interviewer_id != user.id and user.role != "Chief"):
        raise HTTPException(404, "No such session")
    db.info["owner_id"] = item.interviewer_id


def owner(db: Db, user: User) -> None:
    if db.info["owner_id"] != user.id:
        raise HTTPException(403, "Only the interviewer can edit")


def clear_link(db: Session, item: InterviewSessionRecord) -> None:
    item.candidate_link_digest = item.candidate_link_expires = None
    db.execute(delete(CandidateGrant).where(CandidateGrant.session_id == item.id))


def invalidate_owned_links(db: Session, account_id: uuid.UUID) -> None:
    rows = (
        select(InterviewSessionRecord)
        .where(
            InterviewSessionRecord.interviewer_id == account_id,
            InterviewSessionRecord.candidate_link_digest.is_not(None),
        )
        .with_for_update()
    )
    for item in db.scalars(rows):
        clear_link(db, item)


def candidate_access(
    db: Session, sid: uuid.UUID, at: datetime, value: str, *, redeem: bool = False
) -> InterviewSessionRecord:
    denied = HTTPException(401, "Ask the interviewer for a new link.")
    if not value:
        raise denied
    session = InterviewSessionRecord
    credential = digest(value)
    if redeem:
        valid = session.candidate_link_digest == credential
    else:
        valid = (
            select(CandidateGrant)
            .where(
                CandidateGrant.session_id == sid,
                CandidateGrant.digest == credential,
                CandidateGrant.expires > at,
            )
            .exists()
        )
    check = select(session.id).where(
        session.id == sid,
        valid,
        session.candidate_link_expires > at,
        session.submitted_at.is_(None)
        | (session.submitted_at > at - timedelta(minutes=5)),
    )
    # Invalid credentials must never wait for or acquire an interview lock.
    if db.scalar(check) is None:
        raise denied
    item = db.get(session, sid, with_for_update=True, populate_existing=True)
    # Replacement or revocation may have committed while we waited.
    if item is None or db.scalar(check) is None:
        raise denied
    return item


def shared_part(db: Session, item: InterviewSessionRecord) -> str | None:
    if item.status == "submitted":
        return db.scalar(
            select(EventRecord.section_id)
            .where(
                EventRecord.session_id == item.id, EventRecord.type == "score_submitted"
            )
            .order_by(EventRecord.id.desc())
            .limit(1)
        )
    return item.current_section_id


def live_access(
    connection: HTTPConnection,
    db: Session,
    at: datetime,
    sid: uuid.UUID,
    part: str,
    guest: bool,
) -> tuple[InterviewSessionRecord, bool, datetime]:
    """Check a live socket against the session, part and its credential.

    Returns:
        The session, whether the socket may edit, and when its access runs
        out unless renewed: the link, cookie, login or read window.
    """
    if guest:
        value = connection.cookies.get(f"candidate_{sid}", "")
        item = candidate_access(db, sid, at, value)
        if shared_part(db, item) != part:
            raise HTTPException(403, "Part changed")
        grant = db.scalar(
            select(CandidateGrant.expires).where(
                CandidateGrant.session_id == sid,
                CandidateGrant.digest == digest(value),
            )
        )
        ends = [d for d in (grant, item.candidate_link_expires) if d is not None]
        if item.submitted_at is not None:
            ends.append(item.submitted_at + timedelta(minutes=5))
        return item, item.status == "in_progress", min(ends)
    actor = current(connection, db, at)
    staff_item = db.get(
        InterviewSessionRecord, sid, with_for_update=True, populate_existing=True
    )
    if not staff_item or (
        actor.id != staff_item.interviewer_id and actor.role != "Chief"
    ):
        raise HTTPException(404, "No such session")
    login_ends = db.scalar(
        select(Credential.expires).where(
            Credential.digest == digest(connection.cookies.get("minos", "")),
            Credential.kind == "session",
        )
    )
    return (
        staff_item,
        (
            staff_item.interviewer_id == actor.id
            and staff_item.status == "in_progress"
            and staff_item.current_section_id == part
        ),
        login_ends or at,
    )

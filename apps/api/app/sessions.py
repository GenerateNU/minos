"""Sessions, scores, lock and events, from specs 02 and 06.

Access is checked in policy before loading interview data.

Error messages name ids and fields only, never what was typed, so candidate
text never comes back in an error or reaches a log.
"""

import secrets
import uuid
from datetime import datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, field_validator
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app import auth, board, policy, rooms, scoring
from app.clock import now
from app.db import get_db
from app.tables import (
    Account,
    CandidateGrant,
    CycleRecord,
    EventRecord,
    HintUsedRecord,
    InterviewSessionRecord,
    LiveRoom,
    RedFlagRecord,
    ScoreRecord,
    SectionNoteRecord,
    TemplateRecord,
)
from app.template import Material, Section, Template

router = APIRouter(dependencies=[Depends(policy.session_access)])

Db = Annotated[Session, Depends(get_db)]
Now = Annotated[datetime, Depends(now)]


def not_blank(value: str, field: str) -> str:
    """Check that text is not blank.

    Args:
        value: The text.
        field: Its name, for the error.

    Returns:
        The text, stripped.

    Raises:
        ValueError: If it is empty or only whitespace.
    """
    if not value.strip():
        raise ValueError(f"{field} can't be blank")
    return value.strip()


# Requests


class NewCycle(BaseModel):
    name: str

    @field_validator("name")
    @classmethod
    def name_not_blank(cls, value: str) -> str:
        return not_blank(value, "name")


class NewSession(BaseModel, extra="forbid"):
    cycle_id: uuid.UUID
    template_id: str
    template_version: int
    format: str
    candidate_name: str
    candidate_email: str | None = None

    @field_validator("candidate_name")
    @classmethod
    def name_not_blank(cls, value: str) -> str:
        return not_blank(value, "candidate_name")

    @field_validator("candidate_email")
    @classmethod
    def email_shape(cls, value: str | None) -> str | None:
        """Light check: one @ with text on both sides and no spaces."""
        if value is None:
            return None
        local, at, domain = value.strip().partition("@")
        if not at or not local or not domain or "@" in domain or " " in value.strip():
            raise ValueError("candidate_email needs one @ between a name and a domain")
        return value.strip()


class CurrentPart(BaseModel):
    """The part to move to. None is wrap up."""

    section_id: str | None


class ScoreIn(BaseModel):
    level: int | None
    evidence: str = ""


class RedFlagIn(BaseModel):
    raised: bool
    note: str = ""


class Text(BaseModel):
    text: str


class HintIn(BaseModel):
    used: bool


class Recording(BaseModel):
    url: str | None

    @field_validator("url")
    @classmethod
    def http_only(cls, value: str | None) -> str | None:
        """Only http and https links, so a scorecard link can't run code."""
        if value is None or not value.strip():
            return None
        scheme, sep, rest = value.strip().partition("://")
        if not sep or scheme.lower() not in ("http", "https") or not rest:
            raise ValueError("url must be an http or https link")
        return value.strip()


class DecisionIn(BaseModel):
    decision: Literal["strong", "maybe", "not_yet"]
    rationale: str

    @field_validator("rationale")
    @classmethod
    def rationale_not_blank(cls, value: str) -> str:
        return not_blank(value, "rationale")


# Responses


class Cycle(BaseModel, from_attributes=True):
    active: bool
    id: uuid.UUID
    name: str


class TemplateSummary(BaseModel):
    id: str
    version: int
    name: str


class ScoreOut(BaseModel):
    level: int | None
    evidence: str


class RedFlagOut(BaseModel):
    note: str


class Totals(BaseModel):
    total: int
    max: int
    scored: int
    criteria: int
    needs_discussion: bool


class MissingPart(BaseModel):
    """What blocks submit in one part. section_id None is wrap up."""

    section_id: str | None
    items: list[str]


class InterviewSession(BaseModel):
    """The interviewer's view of a session."""

    id: uuid.UUID
    can_edit: bool
    cycle_id: uuid.UUID
    template: Template
    format: str
    candidate_name: str
    candidate_email: str | None
    recording_url: str | None
    current_section_id: str | None
    strengths: str
    status: Literal["in_progress", "submitted"]
    decision: Literal["strong", "maybe", "not_yet"] | None
    decision_rationale: str | None
    scores: dict[str, ScoreOut]
    red_flags: dict[str, RedFlagOut]
    notes: dict[str, str]
    hints_used: dict[str, list[int]]
    seconds: dict[str, int]
    totals: Totals
    missing: list[MissingPart]


class CandidateMaterial(Material):
    """A material plus its position in the part."""

    index: int


class CandidateSection(BaseModel):
    id: str
    title: str
    type: Literal["questions", "whiteboard", "checklist"]
    prompt: str
    materials: list[CandidateMaterial]


class CandidateView(BaseModel):
    """What the candidate sees: the current part's prompt and their materials."""

    section: CandidateSection | None


# Helpers


def find(db: Session, session_id: uuid.UUID) -> InterviewSessionRecord:
    """Look up a session.

    Args:
        db: The database session.
        session_id: The session id.

    Returns:
        The session.

    Raises:
        HTTPException: 404 if there is no such session.
    """
    found = db.get(InterviewSessionRecord, session_id)
    if found is None:
        raise HTTPException(404, "No such session")
    return found


def editable(db: Session, session_id: uuid.UUID) -> InterviewSessionRecord:
    """Look up a session that can still be changed.

    Args:
        db: The database session.
        session_id: The session id.

    Returns:
        The session.

    Raises:
        HTTPException: 409 if it has been submitted.
    """
    found = locked_session(db, session_id)
    if found.status == "submitted":
        raise HTTPException(409, "This session is submitted. A Chief can unlock it.")
    return found


def snapshot(found: InterviewSessionRecord) -> Template:
    return Template.model_validate(found.template_snapshot)


def section_of(template: Template, section_id: str) -> Section:
    """Find a part in a template.

    Args:
        template: The session's template snapshot.
        section_id: The part's id.

    Returns:
        The part.

    Raises:
        HTTPException: 422 if the template has no such part.
    """
    section = next((s for s in template.sections if s.id == section_id), None)
    if section is None:
        raise HTTPException(422, f"No section {section_id}")
    return section


def record(
    db: Session,
    found: InterviewSessionRecord,
    kind: str,
    at: datetime,
    section_id: str | None = None,
    **data: str | int | bool,
) -> None:
    """Add an event. Data is ids and numbers only, never free text.

    Args:
        db: The database session.
        found: The session.
        kind: The event type.
        at: When it happened.
        section_id: The part it is about, if any.
        **data: Ids, numbers and on or off values.
    """
    db.add(
        EventRecord(
            actor_id=db.info["actor"].id,
            session_id=found.id,
            type=kind,
            section_id=section_id,
            data=data,
            at=at,
        )
    )


def move_to(
    db: Session, found: InterviewSessionRecord, section_id: str | None, at: datetime
) -> None:
    """End the open part, if any, and start the next one, if any.

    Args:
        db: The database session.
        found: The session.
        section_id: The part to move to, or None for wrap up.
        at: The time.
    """
    if section_id == found.current_section_id:
        return
    if found.current_section_id is not None:
        record(db, found, "part_ended", at, found.current_section_id)
    if section_id is not None:
        record(db, found, "part_started", at, section_id)
    found.current_section_id = section_id


def build_view(
    db: Session, found: InterviewSessionRecord, at: datetime
) -> InterviewSession:
    """Assemble the interviewer's view of a session.

    Args:
        db: The database session.
        found: The session.
        at: The current time, for a part that is still open.

    Returns:
        The session with its scores, totals and time per part.
    """
    template = snapshot(found)
    where = {"session_id": found.id}
    scores = {
        r.criterion_id: scoring.Score(r.level, r.evidence)
        for r in db.scalars(select(ScoreRecord).filter_by(**where))
    }
    flags = {
        r.red_flag_id: RedFlagOut(note=r.note)
        for r in db.scalars(select(RedFlagRecord).filter_by(**where))
    }
    notes = {
        r.section_id: r.text
        for r in db.scalars(select(SectionNoteRecord).filter_by(**where))
    }
    hints: dict[str, list[int]] = {}
    for r in db.scalars(
        select(HintUsedRecord).filter_by(**where).order_by(HintUsedRecord.hint_index)
    ):
        hints.setdefault(r.section_id, []).append(r.hint_index)
    events = db.execute(
        select(EventRecord.type, EventRecord.section_id, EventRecord.at)
        .filter_by(**where)
        .order_by(EventRecord.id)
    )
    totals = scoring.totals(template, scores, len(flags))
    return InterviewSession(
        can_edit=found.interviewer_id == db.info["actor"].id,
        id=found.id,
        cycle_id=found.cycle_id,
        template=template,
        format=found.format,
        candidate_name=found.candidate_name,
        candidate_email=found.candidate_email,
        recording_url=found.recording_url,
        current_section_id=found.current_section_id,
        strengths=found.strengths,
        status=found.status,
        decision=found.decision,
        decision_rationale=found.decision_rationale,
        scores={
            k: ScoreOut(level=v.level, evidence=v.evidence) for k, v in scores.items()
        },
        red_flags=flags,
        notes=notes,
        hints_used=hints,
        seconds=scoring.seconds_per_part(template, events, at),
        totals=Totals(**vars(totals)),
        missing=[
            MissingPart(section_id=m.section_id, items=m.items)
            for m in scoring.missing(template, scores, found.strengths)
        ],
    )


def saved(db: Session, found: InterviewSessionRecord, at: datetime) -> InterviewSession:
    """Commit, then return the session's view.

    Args:
        db: The database session.
        found: The session.
        at: The current time.

    Returns:
        The interviewer's view.
    """
    db.commit()
    return build_view(db, found, at)


# Cycles and templates


@router.get("/cycles")
def list_cycles(db: Db) -> list[Cycle]:
    rows = db.scalars(select(CycleRecord).order_by(CycleRecord.created_at))
    return [Cycle.model_validate(r) for r in rows]


@router.post("/cycles", dependencies=[Depends(policy.chief)])
def create_cycle(body: NewCycle, db: Db) -> Cycle:
    policy.serialize(db)
    if db.scalar(select(CycleRecord).filter_by(name=body.name)) is not None:
        raise HTTPException(422, "A cycle with that name already exists")
    cycle = CycleRecord(
        name=body.name, active=db.scalar(select(CycleRecord.id).limit(1)) is None
    )
    db.add(cycle)
    db.commit()
    return Cycle.model_validate(cycle)


@router.put("/cycles/{cycle_id}/active", dependencies=[Depends(policy.chief)])
def activate_cycle(cycle_id: uuid.UUID, db: Db) -> Cycle:
    policy.serialize(db)
    cycle = db.get(CycleRecord, cycle_id)
    if not cycle:
        raise HTTPException(404, "Unknown cycle")
    db.execute(update(CycleRecord).where(CycleRecord.active).values(active=False))
    cycle.active = True
    db.commit()
    return Cycle.model_validate(cycle)


@router.get("/templates")
def list_templates(db: Db) -> list[TemplateSummary]:
    rows = db.scalars(
        select(TemplateRecord).order_by(TemplateRecord.id, TemplateRecord.version)
    )
    return [
        TemplateSummary(id=r.id, version=r.version, name=str(r.content["name"]))
        for r in rows
    ]


@router.get("/templates/{template_id}/{version}")
def read_template(template_id: str, version: int, db: Db) -> Template:
    found = db.get(TemplateRecord, (template_id, version))
    if found is None:
        raise HTTPException(404, "No such template version")
    return Template.model_validate(found.content)


# Sessions


class SessionSummary(BaseModel):
    id: uuid.UUID
    cycle_id: uuid.UUID
    candidate_name: str
    interviewer_email: str
    status: Literal["in_progress", "submitted"]
    needs_decision: bool


@router.get("/sessions")
def list_sessions(db: Db, user: policy.User) -> list[SessionSummary]:
    s = InterviewSessionRecord
    rows = db.execute(
        select(
            s.id,
            s.cycle_id,
            s.candidate_name,
            Account.email.label("interviewer_email"),
            s.status,
            ((s.status == "submitted") & s.decision.is_(None)).label("needs_decision"),
        )
        .join(Account, s.interviewer_id == Account.id)
        .where(policy.overview_filter(user))
        .order_by(s.created_at.desc(), s.id)
    )
    return [SessionSummary.model_validate(row) for row in rows.mappings()]


@router.post("/sessions")
def create_session(body: NewSession, db: Db, at: Now) -> InterviewSession:
    found_template = db.get(TemplateRecord, (body.template_id, body.template_version))
    if found_template is None:
        raise HTTPException(404, "No such template version")
    if db.get(CycleRecord, body.cycle_id) is None:
        raise HTTPException(422, "No such cycle")
    template = Template.model_validate(found_template.content)
    if body.format not in template.formats:
        raise HTTPException(422, f"Template has no format {body.format}")
    found = InterviewSessionRecord(
        interviewer_id=db.info["actor"].id,
        cycle_id=body.cycle_id,
        template_id=template.id,
        template_version=template.version,
        template_snapshot=found_template.content,
        format=body.format,
        candidate_name=body.candidate_name,
        candidate_email=body.candidate_email,
        current_section_id=None,
        strengths="",
        status="in_progress",
        created_at=at,
    )
    db.add(found)
    db.flush()
    for part in template.sections:
        if part.type == "whiteboard":
            try:
                scene = board.starting_scene(part.starting_scene)
            except ValueError:
                raise HTTPException(422, "Invalid starting scene") from None
            db.add(
                LiveRoom(
                    session_id=found.id,
                    section_id=part.id,
                    material_index=-1,
                    content=scene,
                )
            )
    move_to(db, found, template.sections[0].id, at)
    return saved(db, found, at)


@router.get("/sessions/{session_id}")
def read_session(session_id: uuid.UUID, db: Db, at: Now) -> InterviewSession:
    return build_view(db, find(db, session_id), at)


@router.put("/sessions/{session_id}/current", dependencies=[Depends(policy.owner)])
def set_current(
    session_id: uuid.UUID, body: CurrentPart, db: Db, at: Now
) -> InterviewSession:
    # Live work is saved first, and sockets learn the new part after commit.
    with rooms.hub.pause(session_id):
        found = editable(db, session_id)
        if body.section_id is not None:
            section_of(snapshot(found), body.section_id)
        move_to(db, found, body.section_id, at)
        return saved(db, found, at)


@router.put(
    "/sessions/{session_id}/scores/{criterion_id}", dependencies=[Depends(policy.owner)]
)
def set_score(
    session_id: uuid.UUID, criterion_id: str, body: ScoreIn, db: Db, at: Now
) -> InterviewSession:
    found = editable(db, session_id)
    template = snapshot(found)
    if criterion_id not in {c.id for c in template.criteria}:
        raise HTTPException(422, f"No criterion {criterion_id}")
    if body.level is not None and body.level not in {lv.value for lv in template.scale}:
        raise HTTPException(422, f"Level for {criterion_id} is not on the scale")
    row = db.get(ScoreRecord, (found.id, criterion_id))
    if row is None:
        row = ScoreRecord(session_id=found.id, criterion_id=criterion_id)
        db.add(row)
    row.level, row.evidence, row.updated_at = body.level, body.evidence, at
    return saved(db, found, at)


@router.put(
    "/sessions/{session_id}/red-flags/{red_flag_id}",
    dependencies=[Depends(policy.owner)],
)
def set_red_flag(
    session_id: uuid.UUID, red_flag_id: str, body: RedFlagIn, db: Db, at: Now
) -> InterviewSession:
    found = editable(db, session_id)
    if red_flag_id not in {f.id for f in snapshot(found).red_flags}:
        raise HTTPException(422, f"No red flag {red_flag_id}")
    row = db.get(RedFlagRecord, (found.id, red_flag_id))
    if body.raised:
        if row is None:
            row = RedFlagRecord(
                session_id=found.id, red_flag_id=red_flag_id, raised_at=at
            )
            db.add(row)
            record(db, found, "red_flag_toggled", at, red_flag=red_flag_id, raised=True)
        row.note = body.note
    elif row is not None:
        db.delete(row)
        record(db, found, "red_flag_toggled", at, red_flag=red_flag_id, raised=False)
    return saved(db, found, at)


@router.put(
    "/sessions/{session_id}/notes/{section_id}", dependencies=[Depends(policy.owner)]
)
def set_notes(
    session_id: uuid.UUID, section_id: str, body: Text, db: Db, at: Now
) -> InterviewSession:
    found = editable(db, session_id)
    section_of(snapshot(found), section_id)
    row = db.get(SectionNoteRecord, (found.id, section_id))
    if row is None:
        row = SectionNoteRecord(session_id=found.id, section_id=section_id)
        db.add(row)
    row.text, row.updated_at = body.text, at
    return saved(db, found, at)


@router.put(
    "/sessions/{session_id}/hints/{section_id}/{index}",
    dependencies=[Depends(policy.owner)],
)
def set_hint_used(
    session_id: uuid.UUID, section_id: str, index: int, body: HintIn, db: Db, at: Now
) -> InterviewSession:
    found = editable(db, session_id)
    section = section_of(snapshot(found), section_id)
    if not 0 <= index < len(section.hints):
        raise HTTPException(422, f"No hint {index} in {section_id}")
    row = db.get(HintUsedRecord, (found.id, section_id, index))
    if body.used and row is None:
        db.add(
            HintUsedRecord(
                session_id=found.id, section_id=section_id, hint_index=index, used_at=at
            )
        )
        record(db, found, "hint_used", at, section_id, hint=index)
    elif not body.used and row is not None:
        db.delete(row)
        record(db, found, "hint_unused", at, section_id, hint=index)
    return saved(db, found, at)


@router.put("/sessions/{session_id}/strengths", dependencies=[Depends(policy.owner)])
def set_strengths(
    session_id: uuid.UUID, body: Text, db: Db, at: Now
) -> InterviewSession:
    found = editable(db, session_id)
    found.strengths = body.text
    return saved(db, found, at)


@router.put("/sessions/{session_id}/recording", dependencies=[Depends(policy.owner)])
def set_recording(
    session_id: uuid.UUID, body: Recording, db: Db, at: Now
) -> InterviewSession:
    found = editable(db, session_id)
    found.recording_url = body.url
    return saved(db, found, at)


@router.post("/sessions/{session_id}/submit", dependencies=[Depends(policy.owner)])
def submit(session_id: uuid.UUID, db: Db, at: Now) -> InterviewSession:
    with rooms.hub.pause(session_id):
        found = editable(db, session_id)
        view = build_view(db, found, at)
        if view.missing:
            raise HTTPException(
                422,
                "Submit needs: " + "; ".join(", ".join(m.items) for m in view.missing),
            )
        last = found.current_section_id
        move_to(db, found, None, at)
        found.status, found.submitted_at = "submitted", at
        record(db, found, "score_submitted", at, last)
        return saved(db, found, at)


@router.post("/sessions/{session_id}/unlock", dependencies=[Depends(policy.chief)])
def unlock(session_id: uuid.UUID, db: Db, at: Now) -> InterviewSession:
    with rooms.hub.pause(session_id):
        found = locked_session(db, session_id)
        if found.status != "submitted":
            raise HTTPException(409, "Only a submitted session can be unlocked")
        record(
            db, found, "score_unlocked", at, cleared_decision=found.decision is not None
        )
        policy.clear_link(db, found)
        found.status, found.submitted_at = "in_progress", None
        found.decision = found.decision_rationale = found.decided_at = None
        return saved(db, found, at)


@router.put("/sessions/{session_id}/decision", dependencies=[Depends(policy.chief)])
def set_decision(
    session_id: uuid.UUID, body: DecisionIn, db: Db, at: Now
) -> InterviewSession:
    found = locked_session(db, session_id)
    if found.status != "submitted":
        raise HTTPException(409, "A decision needs a submitted session")
    found.decision, found.decision_rationale, found.decided_at = (
        body.decision,
        body.rationale,
        at,
    )
    record(db, found, "decision_recorded", at)
    return saved(db, found, at)


@router.get("/sessions/{session_id}/candidate")
def candidate_view(session_id: uuid.UUID, db: Db) -> CandidateView:
    found = find(db, session_id)
    part = policy.shared_part(db, found)
    if part is None:
        return CandidateView(section=None)
    section = section_of(snapshot(found), part)
    return CandidateView(
        section=CandidateSection(
            id=section.id,
            title=section.title,
            type=section.type,
            prompt=section.prompt,
            materials=[
                CandidateMaterial(**m.model_dump(), index=i)
                for i, m in enumerate(section.materials)
                if m.audience != "interviewer"
            ],
        )
    )


def locked_session(db: Session, session_id: uuid.UUID) -> InterviewSessionRecord:
    item = find(db, session_id)
    db.refresh(item, with_for_update=True)
    return item


@router.post(
    "/sessions/{session_id}/candidate-link", dependencies=[Depends(policy.owner)]
)
def issue_link(session_id: uuid.UUID, request: Request, db: Db, at: Now) -> auth.Link:
    # Serialize with staff changes and recheck the login after waiting.
    policy.serialize(db)
    policy.current(request, db, at)
    item = editable(db, session_id)
    policy.clear_link(db, item)
    token = secrets.token_urlsafe(32)
    item.candidate_link_digest = policy.digest(token)
    item.candidate_link_expires = at + timedelta(hours=24)
    db.commit()
    rooms.hub.changed(session=session_id)
    return auth.Link(url=f"{policy.origin()}/c/{session_id}#{token}")


@router.delete("/sessions/{session_id}/candidate-link")
def revoke_link(session_id: uuid.UUID, db: Db) -> None:
    # session_access already restricts this to the owner and Chiefs.
    item = locked_session(db, session_id)
    policy.clear_link(db, item)
    db.commit()
    rooms.hub.changed(session=session_id)


guest = APIRouter()


class CandidateToken(BaseModel):
    token: str


@guest.post("/candidate/{session_id}")
def redeem_link(
    session_id: uuid.UUID, body: CandidateToken, db: Db, at: Now, response: Response
) -> CandidateView:
    policy.candidate_access(db, session_id, at, body.token, redeem=True)
    grant = secrets.token_urlsafe(32)
    db.add(
        CandidateGrant(
            session_id=session_id,
            digest=policy.digest(grant),
            expires=at + timedelta(hours=12),
        )
    )
    view = candidate_view(session_id, db)
    db.commit()
    auth.cookie(response, f"candidate_{session_id}", grant, 43200)
    return view


@guest.get("/candidate/{session_id}")
def read_candidate(
    session_id: uuid.UUID, request: Request, db: Db, at: Now
) -> CandidateView:
    policy.candidate_access(
        db, session_id, at, request.cookies.get(f"candidate_{session_id}", "")
    )
    return candidate_view(session_id, db)


class SavedRoom(BaseModel):
    section_id: str
    material_index: int
    content: str | list[board.Element]


@router.get("/sessions/{session_id}/work")
def saved_work(session_id: uuid.UUID, db: Db) -> list[SavedRoom]:
    rooms = db.scalars(select(LiveRoom).where(LiveRoom.session_id == session_id))
    return [SavedRoom.model_validate(room, from_attributes=True) for room in rooms]

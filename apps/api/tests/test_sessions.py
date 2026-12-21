"""Tests for sessions, scores, lock and events, from specs 02 and 06.

Each test runs against the test database inside a transaction that is rolled
back, with the API's database and clock swapped for test ones. Sessions use
the fictional seed library template, so no real template content is used.
"""

import json
import logging
import os
from collections.abc import Callable, Iterator
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete, func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.clock import now
from app.db import Base, get_db
from app.main import app
from app.tables import InterviewSessionRecord, TemplateRecord

SEED_PATH = Path(__file__).resolve().parents[3] / "templates" / "demo-seed-library.json"
TEMPLATE_ID = "seed-sessions-test"

# Typed as candidate data, to check it never shows up where it shouldn't.
MARKER = "CANDIDATE-MARKER-9c1e"
NOTE_MARKER = "INTERVIEWER-NOTE-MARKER-41d0"

SECTIONS = ["orientation", "sorting", "shelf"]
CRITERIA = {
    "orientation": ["visitor-needs", "packet-labels"],
    "sorting": ["inventory-count", "sorting-plan"],
    "shelf": ["shelf-layout", "unknown-packets"],
    None: ["demo-summary"],
}
ALL_CRITERIA = [c for ids in CRITERIA.values() for c in ids]


class Clock:
    """A clock the tests move by hand."""

    def __init__(self) -> None:
        self.time = datetime(2027, 2, 1, 14, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.time

    def advance(self, seconds: int) -> None:
        """Move the clock forward.

        Args:
            seconds: How far to move it.
        """
        self.time += timedelta(seconds=seconds)


def seed_template(version: int = 1) -> dict[str, Any]:
    """Return the seed template, with an interviewer note on the shelf part.

    Args:
        version: The version to give it.

    Returns:
        The template content as stored in the templates table.
    """
    data: dict[str, Any] = json.loads(SEED_PATH.read_text(encoding="utf-8"))
    data["id"] = TEMPLATE_ID
    data["version"] = version
    shelf = next(s for s in data["sections"] if s["id"] == "shelf")
    shelf["interviewer_note"] = NOTE_MARKER
    return data


@pytest.fixture
def db() -> Iterator[Session]:
    """Open a session on the test database that is rolled back afterwards.

    Yields:
        A session whose commits only reach a savepoint, so nothing persists.
    """
    engine = create_engine(os.environ["DATABASE_URL"])
    connection = engine.connect()
    outer = connection.begin()
    Base.metadata.create_all(connection)
    session = Session(bind=connection, join_transaction_mode="create_savepoint")
    session.add(TemplateRecord(id=TEMPLATE_ID, version=1, content=seed_template()))
    session.flush()
    try:
        yield session
    finally:
        session.close()
        outer.rollback()
        connection.close()
        engine.dispose()


@pytest.fixture
def clock() -> Clock:
    return Clock()


def request_db(db: Session) -> Callable[[], Iterator[Session]]:
    # Share the rollback transaction, never the identity map or actor.
    connection = db.get_bind()

    def per_request() -> Iterator[Session]:
        with Session(connection, join_transaction_mode="create_savepoint") as request:
            yield request

    return per_request


@pytest.fixture
def client(db: Session, clock: Clock) -> Iterator[TestClient]:
    """Call the API with the test database and clock.

    Yields:
        A test client.
    """
    app.dependency_overrides[get_db] = request_db(db)
    app.dependency_overrides[now] = clock
    try:
        from app.auth import login
        from app.tables import Account

        chief = Account(email="chief@example.org", subject="chief", role="Chief")
        db.add(chief)
        db.flush()
        browser = TestClient(app, headers={"Origin": "http://localhost:3000"})
        browser.cookies.set("minos", login(db, chief, clock()))
        db.commit()
        yield browser
    finally:
        app.dependency_overrides.clear()


def new_cycle(client: TestClient, name: str = "Spring 2027") -> str:
    response = client.post("/cycles", json={"name": name})
    assert response.status_code == 200, response.text
    return str(response.json()["id"])


def new_session(client: TestClient, cycle_id: str | None = None, **changes: Any) -> str:
    """Start a session on the seed template.

    Args:
        client: The test client.
        cycle_id: The cycle, or a new one.
        **changes: Fields to override in the request.

    Returns:
        The session id.
    """
    body = {
        "cycle_id": cycle_id or new_cycle(client),
        "template_id": TEMPLATE_ID,
        "template_version": 1,
        "format": "75",
        "candidate_name": f"Ada {MARKER}",
        "candidate_email": "ada@example.com",
        **changes,
    }
    response = client.post("/sessions", json=body)
    assert response.status_code == 200, response.text
    return str(response.json()["id"])


def score(
    client: TestClient, sid: str, criterion: str, level: int | None, evidence: str
) -> Any:
    return client.put(
        f"/sessions/{sid}/scores/{criterion}",
        json={"level": level, "evidence": evidence},
    )


def fill_everything(client: TestClient, sid: str, level: int = 2) -> None:
    """Score every criterion with evidence and write strengths.

    Args:
        client: The test client.
        sid: The session id.
        level: The level to give every criterion.
    """
    for criterion in ALL_CRITERIA:
        assert score(client, sid, criterion, level, f"Said {MARKER}").status_code == 200
    strengths = client.put(
        f"/sessions/{sid}/strengths", json={"text": f"Calm {MARKER}"}
    )
    assert strengths.status_code == 200


def view(client: TestClient, sid: str) -> dict[str, Any]:
    response = client.get(f"/sessions/{sid}")
    assert response.status_code == 200, response.text
    result: dict[str, Any] = response.json()
    return result


def submitted(client: TestClient) -> str:
    sid = new_session(client)
    fill_everything(client, sid)
    assert client.post(f"/sessions/{sid}/submit").status_code == 200
    return sid


# Score math


def test_total_is_the_sum_of_levels_out_of_criteria_times_top_level(
    client: TestClient,
) -> None:
    sid = new_session(client)
    score(client, sid, "visitor-needs", 3, "x")
    score(client, sid, "shelf-layout", 1, "x")
    score(client, sid, "demo-summary", 2, "")

    totals = view(client, sid)["totals"]

    assert totals == {
        "total": 6,
        "max": 21,
        "scored": 3,
        "criteria": 7,
        "needs_discussion": False,
    }


def test_evidence_without_a_level_adds_nothing_and_is_not_scored(
    client: TestClient,
) -> None:
    sid = new_session(client)
    assert score(client, sid, "visitor-needs", None, "Early note").status_code == 200

    session = view(client, sid)

    assert session["totals"]["total"] == 0
    assert session["totals"]["scored"] == 0
    assert session["scores"]["visitor-needs"] == {
        "level": None,
        "evidence": "Early note",
    }


def test_the_maximum_follows_the_templates_own_scale(
    client: TestClient, db: Session
) -> None:
    data = seed_template(version=2)
    data["scale"] = [{"value": v, "label": f"L{v}"} for v in range(1, 6)]
    for c in data["criteria"]:
        c["anchors"] = {str(v): f"Anchor {v}" for v in range(1, 6)}
    db.add(TemplateRecord(id=TEMPLATE_ID, version=2, content=data))
    db.flush()
    sid = new_session(client, template_version=2)

    assert score(client, sid, "visitor-needs", 5, "x").status_code == 200
    assert view(client, sid)["totals"]["max"] == 35


@pytest.mark.parametrize("level", [0, 4, -1])
def test_a_level_not_on_the_scale_is_rejected(client: TestClient, level: int) -> None:
    sid = new_session(client)

    assert score(client, sid, "visitor-needs", level, "x").status_code == 422


def test_a_criterion_not_in_the_template_is_rejected(client: TestClient) -> None:
    sid = new_session(client)

    assert score(client, sid, "made-up", 2, "x").status_code == 422


def test_submit_is_refused_listing_what_is_missing_by_part(client: TestClient) -> None:
    sid = new_session(client)
    fill_everything(client, sid)
    score(client, sid, "visitor-needs", None, "Said something")
    score(client, sid, "shelf-layout", 2, "   ")
    client.put(f"/sessions/{sid}/strengths", json={"text": "  "})

    missing = view(client, sid)["missing"]
    response = client.post(f"/sessions/{sid}/submit")

    assert missing == [
        {"section_id": "orientation", "items": ["visitor-needs.level"]},
        {"section_id": "shelf", "items": ["shelf-layout.evidence"]},
        {"section_id": None, "items": ["strengths"]},
    ]
    assert response.status_code == 422
    assert view(client, sid)["status"] == "in_progress"


def test_a_complete_session_has_nothing_missing_and_submits(client: TestClient) -> None:
    sid = new_session(client)
    fill_everything(client, sid)

    assert view(client, sid)["missing"] == []
    response = client.post(f"/sessions/{sid}/submit")

    assert response.status_code == 200
    assert response.json()["status"] == "submitted"


def test_needs_discussion_follows_raised_red_flags(client: TestClient) -> None:
    sid = new_session(client)
    flag = f"/sessions/{sid}/red-flags/unlabeled-loan"

    client.put(flag, json={"raised": True, "note": f"Took it {MARKER}"})
    raised = view(client, sid)
    client.put(flag, json={"raised": False})
    lowered = view(client, sid)

    assert raised["totals"]["needs_discussion"] is True
    assert raised["red_flags"] == {"unlabeled-loan": {"note": f"Took it {MARKER}"}}
    assert lowered["totals"]["needs_discussion"] is False
    assert lowered["red_flags"] == {}


def test_a_session_keeps_its_snapshot_when_a_new_version_is_imported(
    client: TestClient, db: Session
) -> None:
    sid = new_session(client)
    changed = seed_template(version=2)
    changed["criteria"] = [c for c in changed["criteria"] if c["id"] != "demo-summary"]
    db.add(TemplateRecord(id=TEMPLATE_ID, version=2, content=changed))
    db.flush()

    session = view(client, sid)

    assert session["template"]["version"] == 1
    assert session["totals"]["max"] == 21
    assert score(client, sid, "demo-summary", 2, "x").status_code == 200


# Lock and unlock


LOCKED_WRITES = [
    ("put", "/scores/visitor-needs", {"level": 1, "evidence": "x"}),
    ("put", "/red-flags/unlabeled-loan", {"raised": True, "note": ""}),
    ("put", "/notes/sorting", {"text": "x"}),
    ("put", "/hints/sorting/0", {"used": True}),
    ("put", "/strengths", {"text": "x"}),
    ("put", "/recording", {"url": "https://example.com/rec"}),
    ("put", "/current", {"section_id": "sorting"}),
    ("post", "/submit", None),
]


@pytest.mark.parametrize(("method", "path", "body"), LOCKED_WRITES)
def test_a_submitted_session_refuses_every_change(
    client: TestClient, method: str, path: str, body: dict[str, Any] | None
) -> None:
    sid = submitted(client)
    before = view(client, sid)

    response = client.request(method, f"/sessions/{sid}{path}", json=body)

    assert response.status_code == 409
    assert view(client, sid) == before


def test_unlock_reopens_clears_the_decision_and_allows_resubmit(
    client: TestClient,
) -> None:
    sid = submitted(client)
    decided = client.put(
        f"/sessions/{sid}/decision", json={"decision": "maybe", "rationale": "Close"}
    )

    unlocked = client.post(f"/sessions/{sid}/unlock")
    rescored = score(client, sid, "visitor-needs", 3, "Better")
    resubmitted = client.post(f"/sessions/{sid}/submit")

    assert decided.status_code == 200
    assert unlocked.status_code == 200
    assert unlocked.json()["status"] == "in_progress"
    assert unlocked.json()["decision"] is None
    assert unlocked.json()["decision_rationale"] is None
    assert rescored.status_code == 200
    assert resubmitted.status_code == 200
    types = [e["type"] for e in events(client, sid)]
    assert types.count("score_submitted") == 2
    assert "score_unlocked" in types
    assert "decision_recorded" in types


def test_unlocking_a_session_that_is_not_submitted_is_refused(
    client: TestClient,
) -> None:
    sid = new_session(client)

    assert client.post(f"/sessions/{sid}/unlock").status_code == 409


def test_a_decision_needs_a_submitted_session(client: TestClient) -> None:
    sid = new_session(client)

    response = client.put(
        f"/sessions/{sid}/decision", json={"decision": "strong", "rationale": "Great"}
    )

    assert response.status_code == 409


@pytest.mark.parametrize(
    "body",
    [
        {"decision": "strong", "rationale": "   "},
        {"decision": "hire", "rationale": "Great"},
    ],
)
def test_a_decision_needs_a_known_value_and_a_rationale(
    client: TestClient, body: dict[str, str]
) -> None:
    sid = submitted(client)

    assert client.put(f"/sessions/{sid}/decision", json=body).status_code == 422


def test_a_decision_is_stored_and_recorded(client: TestClient) -> None:
    sid = submitted(client)

    response = client.put(
        f"/sessions/{sid}/decision", json={"decision": "not_yet", "rationale": "Gaps"}
    )

    assert response.status_code == 200
    assert response.json()["decision"] == "not_yet"
    assert response.json()["decision_rationale"] == "Gaps"


# Time


def events(client: TestClient, sid: str) -> list[dict[str, Any]]:
    """Read a session's events through the database the API uses.

    Args:
        client: The test client, whose database override is used.
        sid: The session id.

    Returns:
        Each event's type, section_id and data, oldest first.
    """
    with closing(app.dependency_overrides[get_db]()) as sessions:
        db: Session = next(sessions)
        rows = db.execute(
            text(
                "SELECT type, section_id, data FROM session_events "
                "WHERE session_id = :sid ORDER BY id"
            ),
            {"sid": sid},
        )
        return [
            {"type": r.type, "section_id": r.section_id, "data": r.data} for r in rows
        ]


def move(client: TestClient, sid: str, section_id: str | None) -> Any:
    return client.put(f"/sessions/{sid}/current", json={"section_id": section_id})


def test_time_per_part_adds_up_across_visits(client: TestClient, clock: Clock) -> None:
    sid = new_session(client)
    clock.advance(60)
    move(client, sid, "sorting")
    clock.advance(30)
    move(client, sid, "orientation")
    clock.advance(15)

    seconds = view(client, sid)["seconds"]

    assert seconds == {"orientation": 75, "sorting": 30, "shelf": 0}


def test_moving_to_the_same_part_adds_no_events(client: TestClient) -> None:
    sid = new_session(client)
    before = len(events(client, sid))

    response = move(client, sid, "orientation")

    assert response.status_code == 200
    assert len(events(client, sid)) == before


def test_a_refresh_does_not_change_time(client: TestClient, clock: Clock) -> None:
    sid = new_session(client)
    clock.advance(40)

    first = view(client, sid)["seconds"]
    second = view(client, sid)["seconds"]

    assert first == second == {"orientation": 40, "sorting": 0, "shelf": 0}


def test_wrap_up_ends_the_open_part_and_starts_none(
    client: TestClient, clock: Clock
) -> None:
    sid = new_session(client)
    clock.advance(20)
    move(client, sid, None)
    clock.advance(500)

    session = view(client, sid)

    assert session["current_section_id"] is None
    assert session["seconds"]["orientation"] == 20


def test_submit_ends_the_open_part(client: TestClient, clock: Clock) -> None:
    sid = new_session(client)
    fill_everything(client, sid)
    clock.advance(10)
    client.post(f"/sessions/{sid}/submit")
    clock.advance(999)

    assert view(client, sid)["seconds"]["orientation"] == 10
    assert events(client, sid)[-2]["type"] == "part_ended"


def test_moving_to_an_unknown_part_is_rejected(client: TestClient) -> None:
    sid = new_session(client)

    assert move(client, sid, "made-up").status_code == 422


# Session input


def test_an_unknown_template_or_version_is_not_found(client: TestClient) -> None:
    cycle = new_cycle(client)
    base = {
        "cycle_id": cycle,
        "format": "75",
        "candidate_name": "Ada",
    }

    unknown_id = client.post(
        "/sessions", json={**base, "template_id": "nope", "template_version": 1}
    )
    unknown_version = client.post(
        "/sessions", json={**base, "template_id": TEMPLATE_ID, "template_version": 9}
    )

    assert unknown_id.status_code == 404
    assert unknown_version.status_code == 404


@pytest.mark.parametrize(
    "changes",
    [
        {"format": "60"},
        {"cycle_id": "00000000-0000-0000-0000-000000000000"},
        {"candidate_name": "   "},
        {"candidate_email": "ada"},
        {"candidate_email": "@example.com"},
        {"candidate_email": "ada@"},
        {"candidate_email": "a@b@c"},
    ],
)
def test_bad_session_input_is_rejected(
    client: TestClient, changes: dict[str, str]
) -> None:
    body = {
        "cycle_id": new_cycle(client),
        "template_id": TEMPLATE_ID,
        "template_version": 1,
        "format": "75",
        "candidate_name": "Ada",
        **changes,
    }

    assert client.post("/sessions", json=body).status_code == 422


def test_email_is_optional(client: TestClient) -> None:
    sid = new_session(client, candidate_email=None)

    assert view(client, sid)["candidate_email"] is None


def test_a_session_starts_on_the_first_part(client: TestClient) -> None:
    sid = new_session(client)

    session = view(client, sid)

    assert session["current_section_id"] == "orientation"
    assert session["status"] == "in_progress"
    assert [e["type"] for e in events(client, sid)] == ["part_started"]


@pytest.mark.parametrize(
    "url", ["javascript:alert(1)", "data:text/html,hi", "ftp://example.com/x", "rec"]
)
def test_a_recording_link_must_be_http_or_https(client: TestClient, url: str) -> None:
    sid = new_session(client)

    response = client.put(f"/sessions/{sid}/recording", json={"url": url})

    assert response.status_code == 422


def test_a_recording_link_can_be_set_and_cleared(client: TestClient) -> None:
    sid = new_session(client)

    client.put(f"/sessions/{sid}/recording", json={"url": "https://example.com/rec"})
    set_url = view(client, sid)["recording_url"]
    client.put(f"/sessions/{sid}/recording", json={"url": None})

    assert set_url == "https://example.com/rec"
    assert view(client, sid)["recording_url"] is None


@pytest.mark.parametrize(
    "path",
    [
        "/red-flags/made-up",
        "/notes/made-up",
        "/hints/made-up/0",
        "/hints/sorting/1",
        "/hints/sorting/-1",
    ],
)
def test_unknown_ids_are_rejected(client: TestClient, path: str) -> None:
    sid = new_session(client)
    body = {"raised": True, "note": "", "text": "x", "used": True}

    assert client.put(f"/sessions/{sid}{path}", json=body).status_code == 422


def test_an_unknown_session_is_not_found(client: TestClient) -> None:
    response = client.get("/sessions/00000000-0000-0000-0000-000000000000")

    assert response.status_code == 404


def test_notes_and_hints_used_save_per_part(client: TestClient) -> None:
    sid = new_session(client)

    client.put(f"/sessions/{sid}/notes/sorting", json={"text": "Counted twice"})
    client.put(f"/sessions/{sid}/hints/shelf/1", json={"used": True})
    client.put(f"/sessions/{sid}/hints/shelf/0", json={"used": True})
    client.put(f"/sessions/{sid}/hints/shelf/1", json={"used": False})
    session = view(client, sid)

    assert session["notes"] == {"sorting": "Counted twice"}
    assert session["hints_used"] == {"shelf": [0]}
    types = [e["type"] for e in events(client, sid)]
    assert types.count("hint_used") == 2
    assert types.count("hint_unused") == 1


# Privacy


def test_the_candidate_view_holds_only_the_prompt_and_candidate_materials(
    client: TestClient,
) -> None:
    sid = new_session(client)
    fill_everything(client, sid)
    client.put(f"/sessions/{sid}/notes/shelf", json={"text": f"Note {MARKER}"})
    client.put(f"/sessions/{sid}/red-flags/unlabeled-loan", json={"raised": True})
    move(client, sid, "shelf")

    response = client.get(f"/sessions/{sid}/candidate")

    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"section"}
    section = body["section"]
    assert set(section) == {"id", "title", "type", "prompt", "materials"}
    assert section["id"] == "shelf"
    assert [(m["audience"], m["index"]) for m in section["materials"]] == [
        ("candidate", 0)
    ]
    raw = response.text
    template = seed_template()
    shelf = next(s for s in template["sections"] if s["id"] == "shelf")
    interviewer_only = [m for m in shelf["materials"] if m["audience"] == "interviewer"]
    for secret in [
        MARKER,
        NOTE_MARKER,
        "ada@example.com",
        *shelf["hints"],
        *[m["content"] for m in interviewer_only],
        *[c["anchors"]["1"] for c in template["criteria"]],
        *[f["text"] for f in template["red_flags"]],
    ]:
        assert secret not in raw


def test_the_candidate_view_on_wrap_up_shows_no_part(client: TestClient) -> None:
    sid = new_session(client)
    move(client, sid, None)

    response = client.get(f"/sessions/{sid}/candidate")

    assert response.status_code == 200
    assert response.json() == {"section": None}


def test_candidate_data_never_reaches_logs_or_error_messages(
    client: TestClient,
    caplog: pytest.LogCaptureFixture,
    capsys: pytest.CaptureFixture[str],
) -> None:
    caplog.set_level(logging.DEBUG)
    sid = new_session(client)
    responses = [
        client.post(
            "/sessions",
            json={
                "cycle_id": new_cycle(client, "Fall"),
                "template_id": TEMPLATE_ID,
                "template_version": 1,
                "format": "75",
                "candidate_name": f"Ada {MARKER}",
                "candidate_email": f"{MARKER}-no-at",
            },
        ),
        score(client, sid, "visitor-needs", 9, f"Said {MARKER}"),
        client.put(f"/sessions/{sid}/recording", json={"url": f"javascript:{MARKER}"}),
        client.post(f"/sessions/{sid}/submit"),
    ]
    fill_everything(client, sid)
    client.put(
        f"/sessions/{sid}/red-flags/unlabeled-loan",
        json={"raised": True, "note": f"Flag {MARKER}"},
    )
    client.put(f"/sessions/{sid}/notes/sorting", json={"text": f"Note {MARKER}"})
    client.post(f"/sessions/{sid}/submit")
    responses.append(score(client, sid, "visitor-needs", 2, f"Late {MARKER}"))

    assert [r.status_code for r in responses] == [422, 422, 422, 422, 409]
    for r in responses:
        assert MARKER not in r.text
    out = capsys.readouterr()
    assert MARKER not in caplog.text
    assert MARKER not in out.out + out.err


def test_event_data_never_holds_free_text(client: TestClient, clock: Clock) -> None:
    sid = new_session(client)
    fill_everything(client, sid)
    client.put(
        f"/sessions/{sid}/red-flags/unlabeled-loan",
        json={"raised": True, "note": f"Flag {MARKER}"},
    )
    client.put(f"/sessions/{sid}/hints/shelf/0", json={"used": True})
    move(client, sid, "shelf")
    client.post(f"/sessions/{sid}/submit")
    client.post(f"/sessions/{sid}/unlock")
    client.post(f"/sessions/{sid}/submit")
    client.put(
        f"/sessions/{sid}/decision", json={"decision": "maybe", "rationale": MARKER}
    )

    known_ids = {*SECTIONS, *ALL_CRITERIA, "unlabeled-loan"}
    for event in events(client, sid):
        for value in (event["data"] or {}).values():
            assert isinstance(value, bool | int) or value in known_ids, event
        assert MARKER not in json.dumps(event)


CANDIDATE_TABLES = {
    "scores",
    "session_red_flags",
    "section_notes",
    "hints_used",
    "session_events",
}


def test_every_table_but_cycles_and_templates_belongs_to_a_session() -> None:
    tables = Base.metadata.tables
    owned = set(tables) - {
        "accounts",
        "pending_staff",
        "credentials",
        "oauth_attempts",
        "cycles",
        "templates",
        "interview_sessions",
    }

    assert owned >= CANDIDATE_TABLES
    for name in owned:
        fks = [
            fk
            for fk in tables[name].foreign_keys
            if fk.parent.name == "session_id"
            and fk.column.table.name == "interview_sessions"
        ]
        assert len(fks) == 1, f"{name} has no session_id link"
        assert fks[0].ondelete == "CASCADE", f"{name} does not cascade"
    (cycle_fk,) = [
        fk
        for fk in tables["interview_sessions"].foreign_keys
        if fk.parent.name == "cycle_id"
    ]
    assert cycle_fk.ondelete == "RESTRICT"


def test_deleting_a_cycles_sessions_deletes_all_their_candidate_data(
    client: TestClient, db: Session
) -> None:
    spring, fall = new_cycle(client, "Spring"), new_cycle(client, "Fall")
    for cycle in (spring, fall):
        sid = new_session(client, cycle_id=cycle)
        assert (
            guest_browser()
            .post(f"/candidate/{sid}", json={"token": issue_link(client, sid)})
            .is_success
        )
        fill_everything(client, sid)
        client.put(f"/sessions/{sid}/notes/sorting", json={"text": "x"})
        client.put(f"/sessions/{sid}/hints/shelf/0", json={"used": True})
        client.put(f"/sessions/{sid}/red-flags/unlabeled-loan", json={"raised": True})
    tables = Base.metadata.tables
    owned = set(tables) - {
        "accounts",
        "pending_staff",
        "credentials",
        "oauth_attempts",
        "cycles",
        "templates",
        "interview_sessions",
    }

    def counts(cycle: str) -> dict[str, int]:
        ids = select(InterviewSessionRecord.id).where(
            InterviewSessionRecord.cycle_id == cycle
        )
        result = {
            name: db.scalar(
                select(func.count())
                .select_from(tables[name])
                .where(tables[name].c.session_id.in_(ids))
            )
            or 0
            for name in owned
        }
        result["interview_sessions"] = (
            db.scalar(select(func.count()).select_from(ids.subquery())) or 0
        )
        return result

    fall_before = counts(fall)
    db.execute(
        delete(InterviewSessionRecord).where(InterviewSessionRecord.cycle_id == spring)
    )
    db.flush()

    assert all(n == 0 for n in counts(spring).values())
    assert counts(fall) == fall_before
    assert all(n > 0 for n in fall_before.values())


def test_a_cycle_with_sessions_cannot_be_deleted_by_mistake(
    client: TestClient, db: Session
) -> None:
    cycle = new_cycle(client)
    new_session(client, cycle_id=cycle)

    with pytest.raises(IntegrityError):
        with db.begin_nested():
            db.execute(text("DELETE FROM cycles WHERE id = :id"), {"id": cycle})


def test_a_cycle_name_is_unique(client: TestClient) -> None:
    new_cycle(client, "Spring 2027")

    assert client.post("/cycles", json={"name": "Spring 2027"}).status_code == 422


def test_cycles_and_templates_are_listed(client: TestClient) -> None:
    new_cycle(client, "Spring 2027")

    cycles = client.get("/cycles").json()
    templates = client.get("/templates").json()

    assert "Spring 2027" in [c["name"] for c in cycles]
    assert {
        "id": TEMPLATE_ID,
        "version": 1,
        "name": seed_template()["name"],
    } in templates


def issue_link(client: TestClient, sid: str) -> str:
    response = client.post(f"/sessions/{sid}/candidate-link")
    assert response.status_code == 200, response.text
    url = response.json()["url"]
    prefix, token = url.split("#")
    assert prefix == f"http://localhost:3000/c/{sid}"
    assert len(token) >= 43
    return str(token)


def guest_browser() -> TestClient:
    return TestClient(app, headers={"Origin": "http://localhost:3000"})


def test_candidate_link_is_private_and_scoped(
    client: TestClient, db: Session, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)
    cycle = new_cycle(client)
    sid, other = new_session(client, cycle), new_session(client, cycle)
    token = issue_link(client, sid)
    guest = guest_browser()
    path = f"/candidate/{sid}"
    body = {"token": token}
    assert guest.get(path).status_code == 401
    assert guest.post(f"/candidate/{other}", json=body).status_code == 401
    for origin in ("", "https://other.example"):
        response = guest.post(path, json=body, headers={"Origin": origin})
        assert response.status_code == 403
    assert TestClient(app).post(path, json=body).status_code == 403
    response = guest.post(path, json=body)
    assert response.status_code == 200
    assert "httponly" in response.headers["set-cookie"].lower()
    assert "no-store" in response.headers["cache-control"]
    assert response.headers["referrer-policy"] == "no-referrer"
    assert token not in response.headers["set-cookie"]
    assert token not in response.text
    assert guest.get(path).json() == client.get(f"/sessions/{sid}/candidate").json()
    assert guest.get(f"/candidate/{other}").status_code == 401
    assert guest.get(f"/sessions/{sid}").status_code == 401
    assert guest.post(f"/sessions/{sid}/candidate-link").status_code == 401
    assert client.get(path).status_code == 401
    assert token not in client.get(f"/sessions/{sid}").text
    for table in ("interview_sessions", "session_events"):
        rows = db.execute(text(f"SELECT row_to_json(t) FROM {table} AS t")).all()
        assert token not in str(rows)
    assert token not in caplog.text


def test_rotation_and_revocation_end_existing_grants(client: TestClient) -> None:
    sid = new_session(client)
    path = f"/candidate/{sid}"
    first = issue_link(client, sid)
    tabs = [guest_browser(), guest_browser()]
    for tab in tabs:
        assert tab.post(path, json={"token": first}).status_code == 200
    second = issue_link(client, sid)
    assert second != first
    for tab in tabs:
        assert tab.get(path).status_code == 401
        assert tab.post(path, json={"token": first}).status_code == 401
        assert tab.post(path, json={"token": second}).status_code == 200
    assert client.delete(f"/sessions/{sid}/candidate-link").is_success
    for tab in tabs:
        assert tab.get(path).status_code == 401
        rejected = tab.post(path, json={"token": second})
        assert rejected.status_code == 401
        assert rejected.json() == tab.post(path, json={"token": "bad"}).json()


@pytest.mark.parametrize("unlock", [True, False])
def test_candidate_access_ends_at_unlock_or_deadline(
    client: TestClient, clock: Clock, unlock: bool
) -> None:
    sid = new_session(client)
    path = f"/candidate/{sid}"
    guest = guest_browser()
    body = {"token": issue_link(client, sid)}
    assert guest.post(path, json=body).status_code == 200
    clock.advance(5400)
    fill_everything(client, sid)
    assert client.post(f"/sessions/{sid}/submit").is_success
    assert client.post(f"/sessions/{sid}/candidate-link").status_code == 409
    clock.advance(299)
    assert guest.get(path).status_code == 200
    if unlock:
        assert client.post(f"/sessions/{sid}/unlock").is_success
    else:
        clock.advance(1)
    assert guest.get(path).status_code == 401
    assert guest.post(path, json=body).status_code == 401


@pytest.mark.parametrize("origin", ["", "https://elsewhere.example"])
def test_staff_socket_rejects_wrong_origin(client: TestClient, origin: str) -> None:
    from starlette.websockets import WebSocketDisconnect

    sid = new_session(client)
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(
            f"/live/staff/{sid}/shelf/-1", headers={"Origin": origin}
        ) as ws:
            ws.receive_json()


def test_open_socket_loses_access_after_revocation(client: TestClient) -> None:
    from starlette.websockets import WebSocketDisconnect

    sid = new_session(client)
    assert client.put(
        f"/sessions/{sid}/current", json={"section_id": "shelf"}
    ).is_success
    guest = guest_browser()
    assert guest.post(
        f"/candidate/{sid}", json={"token": issue_link(client, sid)}
    ).is_success
    with guest.websocket_connect(f"/live/candidate/{sid}/shelf/-1") as ws:
        assert ws.receive_json()["elements"] == []
        assert client.delete(f"/sessions/{sid}/candidate-link").is_success
        with pytest.raises(WebSocketDisconnect) as closed:
            ws.receive_json()
        assert closed.value.code == 4401


def redeem(client: TestClient, sid: str, token: str) -> None:
    assert client.post(f"/candidate/{sid}", json={"token": token}).is_success


def test_independent_cookie_and_link_deadlines(
    client: TestClient, clock: Clock
) -> None:
    sid = new_session(client)
    path = f"/candidate/{sid}"
    token = issue_link(client, sid)
    first, second = guest_browser(), guest_browser()
    redeem(first, sid, token)
    clock.advance(43199)
    assert first.get(path).is_success
    redeem(second, sid, token)
    clock.advance(1)
    assert first.get(path).status_code == 401
    assert second.get(path).is_success
    clock.advance(43199)
    redeem(first, sid, token)
    assert first.get(path).is_success
    clock.advance(1)
    assert first.get(path).status_code == 401
    assert second.post(path, json={"token": token}).status_code == 401


def test_bad_candidate_credentials_never_lock(client: TestClient, db: Session) -> None:
    from sqlalchemy import event

    sid = new_session(client)
    issue_link(client, sid)
    guest = guest_browser()
    guest.cookies.set(f"candidate_{sid}", "bad")
    statements: list[str] = []

    def record(conn: Any, cursor: Any, statement: str, *args: Any) -> None:
        statements.append(statement.upper())

    bind = db.get_bind()
    event.listen(bind, "before_cursor_execute", record)
    try:
        assert guest.get(f"/candidate/{sid}").status_code == 401
        assert guest.post(f"/candidate/{sid}", json={"token": "bad"}).status_code == 401
    finally:
        event.remove(bind, "before_cursor_execute", record)
    assert statements and not any("FOR UPDATE" in sql for sql in statements)


@pytest.mark.parametrize("action", ["disable", "demote"])
def test_staff_change_revokes_only_owned_links(
    client: TestClient, db: Session, clock: Clock, action: str
) -> None:
    from app.auth import login
    from app.tables import Account

    owner = Account(email="owner@example.org", subject="owner", role="Chief")
    db.add(owner)
    db.flush()
    other = guest_browser()
    other.cookies.set("minos", login(db, owner, clock()))
    db.commit()
    cycle = new_cycle(client)
    sid, unaffected = new_session(other, cycle), new_session(client, cycle)
    guest = guest_browser()
    token = issue_link(other, sid)
    redeem(guest, sid, token)
    redeem(guest, unaffected, issue_link(client, unaffected))
    assert client.post(f"/auth/{action}", json={"id": str(owner.id)}).is_success
    assert guest.get(f"/candidate/{sid}").status_code == 401
    assert guest.post(f"/candidate/{sid}", json={"token": token}).status_code == 401
    assert guest.get(f"/candidate/{unaffected}").is_success


@pytest.mark.parametrize("case", ["missing", "foreign", "other", "part", "private"])
def test_candidate_socket_scope(client: TestClient, case: str) -> None:
    from starlette.websockets import WebSocketDisconnect

    cycle = new_cycle(client)
    sid = new_session(client, cycle)
    guest = guest_browser()
    redeem(guest, sid, issue_link(client, sid))
    if case == "other":
        value = guest.cookies[f"candidate_{sid}"]
        sid = new_session(client, cycle)
        redeem(guest, sid, issue_link(client, sid))
        guest.cookies.clear()
        guest.cookies.set(f"candidate_{sid}", value)
    if case != "part":
        assert client.put(
            f"/sessions/{sid}/current", json={"section_id": "shelf"}
        ).is_success
    if case == "missing":
        del guest.headers["Origin"]
    if case == "foreign":
        guest.headers["Origin"] = "https://elsewhere.example"
    index = 1 if case == "private" else -1
    with pytest.raises(WebSocketDisconnect):
        with guest.websocket_connect(f"/live/candidate/{sid}/shelf/{index}") as ws:
            ws.receive_json()


@pytest.mark.parametrize("index", [-1, 0])
def test_late_edit_restores_frozen_room(client: TestClient, index: int) -> None:
    sid = new_session(client)
    fill_everything(client, sid)
    assert client.put(
        f"/sessions/{sid}/current", json={"section_id": "shelf"}
    ).is_success
    guest = guest_browser()
    redeem(guest, sid, issue_link(client, sid))
    with guest.websocket_connect(f"/live/candidate/{sid}/shelf/{index}") as ws:
        initial = ws.receive_json()
        assert initial["editable"]
        assert client.post(f"/sessions/{sid}/submit").is_success
        ws.send_json({"text": "late"} if index == 0 else {"elements": []})
        response = ws.receive_json()
        if "error" not in response:
            assert not response["editable"]
            response = ws.receive_json()
        assert response["error"]
        final = ws.receive_json()
        assert not final["editable"]
        field = "text" if index == 0 else "elements"
        assert final[field] == initial[field]


def test_database_errors_hide_parameters() -> None:
    from app.db import engine

    assert engine().hide_parameters

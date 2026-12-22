"""Tests for live rooms held in memory and saved in the background, spec 03.

Each test covers an item from the approved failure list in the live sync PR.
Sockets come from separate test clients, like separate browsers. Unlike the
other tests these commit for real, because concurrent sockets each need
their own connection, as in production. They use a dedicated local database,
minos_live_test, emptied before and after (see live_database).
"""

import json
import logging
import os
import threading
import time
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any

import anyio
import pytest
from fastapi.testclient import TestClient
from live_database import live_url, wipe
from sqlalchemy import create_engine, delete, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session
from starlette.testclient import WebSocketTestSession
from starlette.websockets import WebSocketDisconnect
from test_sessions import (  # noqa: F401 (fixtures)
    MARKER,
    TEMPLATE_ID,
    Clock,
    fill_everything,
    guest_browser,
    issue_link,
    new_cycle,
    new_session,
    redeem,
    seed_template,
)

from app import rooms
from app.clock import now
from app.main import app
from app.tables import CandidateGrant, InterviewSessionRecord, LiveRoom, TemplateRecord

Message = dict[str, Any]


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def db(monkeypatch: pytest.MonkeyPatch) -> Iterator[Session]:
    """Open a session on the dedicated live test database, emptied before and after.

    Yields:
        A session whose commits are real.
    """
    from app import db as app_db

    url = live_url(os.environ["DATABASE_URL"])
    # Point the app at the live test database for this test only.
    monkeypatch.setenv("DATABASE_URL", url.render_as_string(hide_password=False))
    app_db.engine.cache_clear()
    engine = create_engine(url)
    with engine.begin() as connection:
        wipe(connection)
    try:
        with Session(engine) as session:
            session.add(
                TemplateRecord(id=TEMPLATE_ID, version=1, content=seed_template())
            )
            session.commit()
            yield session
    finally:
        rooms.hub.discard()
        with engine.begin() as connection:
            wipe(connection)
        engine.dispose()
        app_db.engine().dispose()
        app_db.engine.cache_clear()


@pytest.fixture
def client(db: Session, clock: Clock) -> Iterator[TestClient]:
    """Call the API as a Chief, with the test clock.

    Yields:
        A test client.
    """
    from app.auth import login
    from app.tables import Account

    app.dependency_overrides[now] = clock
    try:
        chief = Account(email="chief@example.org", subject="chief", role="Chief")
        db.add(chief)
        db.flush()
        browser = TestClient(app, headers={"Origin": "http://localhost:3000"})
        browser.cookies.set("minos", login(db, chief, clock()))
        db.commit()
        yield browser
    finally:
        app.dependency_overrides.clear()


@pytest.fixture(autouse=True)
def fast(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(rooms, "SAVE_AFTER", 0.3)


def on_shelf(client: TestClient, cycle: str | None = None) -> str:
    sid = new_session(client, cycle)
    assert client.put(
        f"/sessions/{sid}/current", json={"section_id": "shelf"}
    ).is_success
    return sid


def candidate(client: TestClient, sid: str) -> TestClient:
    guest = guest_browser()
    redeem(guest, sid, issue_link(client, sid))
    return guest


def staff_browser(
    db: Session, clock: Clock, role: str = "Chief"
) -> tuple[TestClient, Any]:
    from app.auth import login
    from app.tables import Account

    name = uuid.uuid4().hex[:8]
    person = Account(email=f"{name}@example.org", subject=name, role=role)
    db.add(person)
    db.flush()
    browser = guest_browser()
    browser.cookies.set("minos", login(db, person, clock()))
    db.commit()
    return browser, person


@contextmanager
def socket(
    browser: TestClient, sid: str, index: int = -1, part: str = "shelf"
) -> Iterator[WebSocketTestSession]:
    role = "staff" if "minos" in browser.cookies else "candidate"
    with browser.websocket_connect(f"/live/{role}/{sid}/{part}/{index}") as ws:
        yield ws


def get(ws: WebSocketTestSession, timeout: float = 1.0) -> Message:
    """Receive one message, failing if none arrives in time."""

    async def receive() -> Any:
        with anyio.fail_after(timeout):
            return await ws._send_rx.receive()

    message = ws.portal.call(receive)
    if message["type"] == "websocket.close":
        raise WebSocketDisconnect(message.get("code", 1000), message.get("reason"))
    result: Message = json.loads(message["text"])
    return result


def until(
    ws: WebSocketTestSession, check: Callable[[Message], bool], timeout: float = 1.0
) -> Message:
    end = time.monotonic() + timeout
    while True:
        message = get(ws, max(0.01, end - time.monotonic()))
        if check(message):
            return message


def closed(ws: WebSocketTestSession, timeout: float = 1.0) -> int:
    with pytest.raises(WebSocketDisconnect) as error:
        until(ws, lambda _: False, timeout)
    return error.value.code


def silent(
    ws: WebSocketTestSession, check: Callable[[Message], bool], wait: float = 0.5
) -> None:
    with pytest.raises(TimeoutError):
        until(ws, check, wait)


def rect(eid: str, version: int = 1, nonce: int = 0, **changes: Any) -> Message:
    return {
        "id": eid,
        "type": "rectangle",
        "version": version,
        "versionNonce": nonce,
        "isDeleted": False,
        "x": 0,
        "y": 0,
        "width": 10,
        "height": 10,
        **changes,
    }


def stored(db: Session, sid: str, index: int = -1) -> Any:
    db.expire_all()
    row = db.get(LiveRoom, (uuid.UUID(sid), "shelf", index))
    return None if row is None else row.content


def ids(content: list[Message]) -> dict[str, int]:
    return {e["id"]: e["version"] for e in content}


def eventually(check: Callable[[], bool], timeout: float = 2.0) -> None:
    end = time.monotonic() + timeout
    while not check():
        assert time.monotonic() < end, "condition not reached in time"
        time.sleep(0.02)


def draw(ws: WebSocketTestSession, *elements: Message) -> Message:
    ws.send_json({"elements": list(elements)})
    return until(ws, lambda m: "ack" in m or "error" in m)


# Saving and recovery


def test_saved_comes_only_after_a_commit_and_a_failed_save_stays_unsaved(
    client: TestClient,
    db: Session,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    # 1 and 4: never confirm before the commit, never mark a failed save clean.
    sid = on_shelf(client)
    real = rooms.store

    def down(*args: Any) -> Any:
        raise OperationalError("UPDATE live_rooms", {}, Exception("connection lost"))

    monkeypatch.setattr(rooms, "store", down)
    with socket(client, sid) as ws:
        get(ws)
        assert draw(ws, rect("a", text=MARKER))["ack"] == 1
        silent(ws, lambda m: "saved" in m, 1.0)
        assert stored(db, sid) == []
        assert MARKER not in caplog.text
        assert "save failed" in caplog.text.lower()
        monkeypatch.setattr(rooms, "store", real)
        assert until(ws, lambda m: "saved" in m, 3.0)["saved"] == 1
        assert ids(stored(db, sid)) == {"a": 1}


def test_continuous_drawing_still_saves_within_about_a_second(
    client: TestClient, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    # 2: a steady stream of edits must not keep pushing the save back.
    monkeypatch.setattr(rooms, "SAVE_AFTER", 1.0)
    sid = on_shelf(client)
    with socket(client, sid) as ws:
        get(ws)
        start = time.monotonic()
        version = 0
        while time.monotonic() - start < 2.5:
            version += 1
            draw(ws, rect("a", version))
            if stored(db, sid):
                break
            time.sleep(0.05)
        assert stored(db, sid), "nothing saved while drawing continued"
        assert time.monotonic() - start < 1.5


def test_an_edit_applied_during_a_save_is_not_reported_saved(
    client: TestClient, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    # 3: a snapshot is saved, so later edits stay unsaved until the next save.
    sid = on_shelf(client)
    started, go = threading.Event(), threading.Event()
    real = rooms.store

    def slow(*args: Any) -> Any:
        if not started.is_set():
            started.set()
            assert go.wait(5)
        return real(*args)

    monkeypatch.setattr(rooms, "store", slow)
    with socket(client, sid) as ws:
        get(ws)
        assert draw(ws, rect("a"))["ack"] == 1
        assert started.wait(3)
        assert draw(ws, rect("b"))["ack"] == 2
        go.set()
        assert until(ws, lambda m: "saved" in m, 3)["saved"] == 1
        assert until(ws, lambda m: "saved" in m, 3)["saved"] == 2
    assert ids(stored(db, sid)) == {"a": 1, "b": 1}


@pytest.mark.parametrize("action", ["move", "submit"])
def test_part_change_and_submit_save_live_work_first(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, action: str
) -> None:
    # 5: the debrief must never show a stale board.
    monkeypatch.setattr(rooms, "SAVE_AFTER", 60)
    sid = on_shelf(client)
    fill_everything(client, sid)
    with socket(client, sid) as ws:
        get(ws)
        draw(ws, rect("late-but-accepted"))
        if action == "move":
            response = client.put(f"/sessions/{sid}/current", json={"section_id": None})
        else:
            response = client.post(f"/sessions/{sid}/submit")
        assert response.is_success, response.text
        work = client.get(f"/sessions/{sid}/work").json()
        board = next(r for r in work if r["material_index"] == -1)
        assert ids(board["content"]) == {"late-but-accepted": 1}


@pytest.mark.parametrize("action", ["move", "submit"])
def test_a_failed_required_save_blocks_the_change(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, action: str
) -> None:
    # 29: the action fails clearly and changes nothing.
    monkeypatch.setattr(rooms, "SAVE_AFTER", 60)
    sid = on_shelf(client)
    fill_everything(client, sid)

    def down(*args: Any) -> Any:
        raise OperationalError("UPDATE live_rooms", {}, Exception("connection lost"))

    with socket(client, sid) as ws:
        get(ws)
        draw(ws, rect("a"))
        monkeypatch.setattr(rooms, "store", down)
        if action == "move":
            response = client.put(f"/sessions/{sid}/current", json={"section_id": None})
        else:
            response = client.post(f"/sessions/{sid}/submit")
        assert response.status_code == 503
        assert response.json()["detail"] == (
            "Couldn't save the latest work, so nothing was changed. Try again."
        )
        session = client.get(f"/sessions/{sid}").json()
        assert session["current_section_id"] == "shelf"
        assert session["status"] == "in_progress"
        assert draw(ws, rect("b"))["ack"] == 2


def test_shutdown_saves_every_unsaved_room(
    client: TestClient, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    # 6: SIGTERM runs the lifespan shutdown, which must save first.
    monkeypatch.setattr(rooms, "SAVE_AFTER", 60)
    sid = on_shelf(client)
    with socket(client, sid) as ws:
        get(ws)
        draw(ws, rect("a"))
        rooms.hub.close()
        assert ids(stored(db, sid)) == {"a": 1}
    calls: list[str] = []
    monkeypatch.setattr(rooms.hub, "close", lambda: calls.append("close"))
    with TestClient(app):
        pass
    assert calls == ["close"]


def test_joins_at_the_same_moment_load_one_room() -> None:
    # 7: two copies of one room would split the edits.
    hub = rooms.Hub()
    loads: list[int] = []

    def load() -> tuple[Any, Any]:
        loads.append(1)
        time.sleep(0.2)
        return [], []

    key = (uuid.uuid4(), "shelf", -1)
    found: list[Any] = []
    threads = [
        threading.Thread(target=lambda: found.append(hub.join(key, load)))
        for _ in range(2)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(loads) == 1
    assert found[0] is found[1]


def test_a_deleted_session_is_never_written_back(
    client: TestClient, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    # 8: deleting interview data must stay deleted.
    monkeypatch.setattr(rooms, "SAVE_AFTER", 60)
    sid = on_shelf(client)
    with socket(client, sid) as ws:
        get(ws)
        draw(ws, rect("a"))
        db.execute(delete(InterviewSessionRecord).filter_by(id=uuid.UUID(sid)))
        db.commit()
        rooms.hub.flush(uuid.UUID(sid))
        assert closed(ws) >= 4000
    assert stored(db, sid) is None


def test_rooms_leave_memory_when_everyone_leaves(
    client: TestClient, db: Session
) -> None:
    # 11: memory must not grow with every interview ever opened.
    sid = on_shelf(client)
    with socket(client, sid) as ws:
        get(ws)
        draw(ws, rect("a"))
    eventually(lambda: not rooms.hub.rooms)
    assert ids(stored(db, sid)) == {"a": 1}


# Relay and conflict rules


def test_peers_see_changes_at_once_and_losers_get_the_winner(
    client: TestClient,
) -> None:
    # 9 and 12: version rules hold for relays and for resent elements.
    sid = on_shelf(client)
    guest = candidate(client, sid)
    with socket(client, sid) as staff, socket(guest, sid) as cand:
        get(staff), get(cand)
        draw(cand, rect("a", 2))
        relayed = until(staff, lambda m: m.get("type") == "update", 0.2)
        assert ids(relayed["elements"]) == {"a": 2}
        draw(staff, rect("a", 3, isDeleted=True))
        until(cand, lambda m: m.get("type") == "update", 0.2)
        # A resend of the older version must not restore the element.
        cand.send_json({"elements": [rect("a", 2)]})
        winner = until(cand, lambda m: m.get("type") == "update")
        assert winner["elements"][0]["version"] == 3
        assert winner["elements"][0]["isDeleted"] is True
        silent(staff, lambda m: m.get("type") == "update", 0.3)


def test_an_invalid_batch_is_neither_applied_nor_relayed(client: TestClient) -> None:
    # 13: all or nothing.
    sid = on_shelf(client)
    guest = candidate(client, sid)
    with socket(client, sid) as staff, socket(guest, sid) as cand:
        get(staff), get(cand)
        draw(cand, rect("a"))
        until(staff, lambda m: m.get("type") == "update")
        cand.send_json({"elements": [rect("a", 2), {"id": "b", "type": "image"}]})
        assert "error" in get(cand)
        restored = get(cand)
        assert ids(restored["elements"]) == {"a": 1}
        silent(staff, lambda m: m.get("type") == "update", 0.3)


def test_read_only_viewers_and_old_parts_cannot_edit(
    client: TestClient, db: Session, clock: Clock
) -> None:
    # 14: only the owner edits as staff, and only on the current part.
    sid = on_shelf(client)
    viewer, _ = staff_browser(db, clock)
    with socket(viewer, sid) as watch, socket(client, sid) as owner:
        assert get(watch)["editable"] is False
        assert get(owner)["editable"] is True
        assert "error" in draw(watch, rect("a"))
        assert client.put(
            f"/sessions/{sid}/current", json={"section_id": "sorting"}
        ).is_success
        assert until(owner, lambda m: "editable" in m)["editable"] is False
        assert "error" in draw(owner, rect("b"))
        silent(watch, lambda m: m.get("type") == "update", 0.3)


def test_relays_stay_inside_their_room(client: TestClient) -> None:
    # 15: other sessions and other rooms in the same session hear nothing.
    cycle = new_cycle(client)
    sid, other = on_shelf(client, cycle), on_shelf(client, cycle)
    guest = candidate(client, sid)
    with (
        socket(client, sid) as board,
        socket(client, sid, 0) as code,
        socket(client, other) as elsewhere,
        socket(guest, sid) as cand,
    ):
        for ws in (board, code, elsewhere, cand):
            get(ws)
        draw(cand, rect("a"))
        until(board, lambda m: m.get("type") == "update")
        silent(code, lambda m: "text" in m or "elements" in m, 0.3)
        silent(elsewhere, lambda m: "elements" in m, 0.3)


# Deploy overlap and slow sockets


def test_a_save_merges_newer_stored_boards_instead_of_overwriting(
    client: TestClient, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    # 26: another process saved newer work during a deploy.
    monkeypatch.setattr(rooms, "SAVE_AFTER", 60)
    sid = on_shelf(client)
    with socket(client, sid) as ws:
        get(ws)
        draw(ws, rect("a", 1), rect("b", 1))
        row = db.get(LiveRoom, (uuid.UUID(sid), "shelf", -1))
        assert row is not None
        row.content = [rect("a", 5), rect("c", 1)]
        db.commit()
        rooms.hub.flush(uuid.UUID(sid))
        assert ids(stored(db, sid)) == {"a": 5, "b": 1, "c": 1}


def test_a_save_never_overwrites_code_it_did_not_load(
    client: TestClient, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    # 26: for text, the other process's newer save wins and sockets resync.
    monkeypatch.setattr(rooms, "SAVE_AFTER", 60)
    sid = on_shelf(client)
    guest = candidate(client, sid)
    with socket(guest, sid, 0) as ws:
        get(ws)
        ws.send_json({"text": "mine"})
        until(ws, lambda m: "ack" in m)
        row = db.get(LiveRoom, (uuid.UUID(sid), "shelf", 0))
        assert row is not None
        row.content = "theirs"
        db.commit()
        rooms.hub.flush(uuid.UUID(sid))
        assert closed(ws) == 1012
    assert stored(db, sid, 0) == "theirs"


def test_a_stalled_socket_is_dropped_without_delaying_others(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # 27: outgoing queues are bounded per socket.
    monkeypatch.setattr(rooms, "QUEUE_LIMIT", 5)
    hub = rooms.Hub()
    key = (uuid.uuid4(), "shelf", -1)
    room = hub.join(key, lambda: ([], []))

    def peer() -> rooms.Peer:
        made = rooms.Peer(
            lambda f, *a: f(*a),
            session_id=key[0],
            owner_id=None,
            guest=False,
            account_id=None,
            credential="",
            check=lambda: rooms.Access(editable=True),
        )
        made.editable = True
        hub.attach(made, room)
        return made

    sender, stalled, healthy = peer(), peer(), peer()
    for n in range(1, 21):
        update = {"elements": [rect("a", n, width=1, height=1)]}
        hub.apply(sender, json.dumps(update))
        sender.outbox.clear()
        healthy.outbox.clear()
    assert stalled.closing is not None
    assert healthy.closing is None
    assert stalled not in room.peers


# Ending access


def test_revoking_or_replacing_a_link_closes_every_candidate_socket(
    client: TestClient,
) -> None:
    # 17: including idle tabs. Staff stay connected.
    sid = on_shelf(client)
    guest = candidate(client, sid)
    with (
        socket(guest, sid) as tab,
        socket(guest, sid, 0) as idle,
        socket(client, sid) as staff,
    ):
        for ws in (tab, idle, staff):
            get(ws)
        issue_link(client, sid)
        assert closed(tab) == 4401
        assert closed(idle) == 4401
        draw(staff, rect("still-here"))
    guest = candidate(client, sid)
    with socket(guest, sid) as tab:
        get(tab)
        assert client.delete(f"/sessions/{sid}/candidate-link").is_success
        assert closed(tab) == 4401


def test_submit_freezes_edits_and_the_read_window_closes(
    client: TestClient, clock: Clock, monkeypatch: pytest.MonkeyPatch
) -> None:
    # 18: read only at once, then closed at the five minute deadline.
    monkeypatch.setattr(rooms, "RECHECK_EVERY", 0.2)
    sid = on_shelf(client)
    fill_everything(client, sid)
    guest = candidate(client, sid)
    with socket(guest, sid) as ws:
        get(ws)
        assert client.post(f"/sessions/{sid}/submit").is_success
        assert until(ws, lambda m: "editable" in m)["editable"] is False
        assert "error" in draw(ws, rect("late"))
        clock.advance(301)
        assert closed(ws) == 4401


def test_unlock_closes_sockets_on_the_old_link(client: TestClient) -> None:
    # 19
    sid = on_shelf(client)
    fill_everything(client, sid)
    guest = candidate(client, sid)
    assert client.post(f"/sessions/{sid}/submit").is_success
    with socket(guest, sid) as ws:
        get(ws)
        assert client.post(f"/sessions/{sid}/unlock").is_success
        assert closed(ws) == 4401


def test_logout_closes_that_logins_sockets_only(
    client: TestClient, db: Session, clock: Clock
) -> None:
    # 20
    from app.auth import login
    from app.tables import Account

    sid = on_shelf(client)
    second = guest_browser()
    chief = db.scalar(select(Account).filter_by(email="chief@example.org"))
    assert chief is not None
    second.cookies.set("minos", login(db, chief, clock()))
    db.commit()
    with socket(client, sid) as first_tab, socket(second, sid) as other_login:
        get(first_tab), get(other_login)
        assert client.post("/auth/logout").is_success
        assert closed(first_tab) == 4401
        draw(other_login, rect("still-here"))


@pytest.mark.parametrize("action", ["disable", "demote"])
def test_disable_and_demote_close_their_sockets_only(
    client: TestClient, db: Session, clock: Clock, action: str
) -> None:
    # 21: the person's staff sockets and candidate sockets on their sessions.
    owner_browser, owner = staff_browser(db, clock)
    cycle = new_cycle(client)
    theirs, mine = on_shelf(owner_browser, cycle), on_shelf(client, cycle)
    their_guest, my_guest = candidate(owner_browser, theirs), candidate(client, mine)
    with (
        socket(owner_browser, theirs) as owner_ws,
        socket(owner_browser, mine) as watching,
        socket(their_guest, theirs) as their_cand,
        socket(my_guest, mine) as my_cand,
        socket(client, mine) as my_ws,
    ):
        for ws in (owner_ws, watching, their_cand, my_cand, my_ws):
            get(ws)
        assert client.post(f"/auth/{action}", json={"id": str(owner.id)}).is_success
        for ws in (owner_ws, watching, their_cand):
            assert closed(ws) in (4401, 4403)
        draw(my_cand, rect("still-here"))
        until(my_ws, lambda m: m.get("type") == "update")


@pytest.mark.parametrize("who", ["candidate", "staff"])
def test_expiry_ends_an_open_socket(
    client: TestClient, clock: Clock, monkeypatch: pytest.MonkeyPatch, who: str
) -> None:
    # 22: the candidate cookie and the staff login both last 12 hours.
    monkeypatch.setattr(rooms, "RECHECK_EVERY", 0.2)
    sid = on_shelf(client)
    browser = candidate(client, sid) if who == "candidate" else client
    with socket(browser, sid) as ws:
        get(ws)
        clock.advance(12 * 3600 + 1)
        assert closed(ws) == 4401


def test_changes_outside_the_api_are_caught_by_the_recheck(
    client: TestClient, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    # 23: an operator command never pushes, so the backup must run.
    monkeypatch.setattr(rooms, "RECHECK_EVERY", 0.3)
    sid = on_shelf(client)
    guest = candidate(client, sid)
    with socket(guest, sid) as ws:
        get(ws)
        db.execute(delete(CandidateGrant).filter_by(session_id=uuid.UUID(sid)))
        db.commit()
        assert closed(ws) == 4401


def test_a_revoke_during_a_join_still_closes_the_socket(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    # 24: register before the final check, so the push reaches the socket.
    from app import policy

    sid = on_shelf(client)
    guest = candidate(client, sid)
    real = policy.live_access
    checked, release = threading.Event(), threading.Event()

    def held(*args: Any, **kwargs: Any) -> Any:
        result = real(*args, **kwargs)
        if not checked.is_set():
            # Release the row lock, so the revoke commits while the join
            # check is still deciding, the narrowest real race.
            args[1].commit()
            checked.set()
            assert release.wait(5)
        return result

    monkeypatch.setattr(policy, "live_access", held)
    with socket(guest, sid) as ws:
        assert checked.wait(3)
        threading.Timer(0.3, release.set).start()
        assert client.delete(f"/sessions/{sid}/candidate-link").is_success
        assert closed(ws, 2) == 4401


def test_errors_and_closes_never_leak_content_or_secrets(
    client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    # 25
    caplog.set_level(logging.DEBUG)
    sid = on_shelf(client)
    token = issue_link(client, sid)
    stranger = guest_browser()
    with socket(stranger, sid) as ws:
        assert closed(ws) == 4401
    guest = guest_browser()
    redeem(guest, sid, token)
    with socket(guest, sid) as ws:
        get(ws)
        ws.send_json({"elements": [{"id": MARKER, "type": "image"}]})
        error = get(ws)
        assert MARKER not in str(error)
    assert MARKER not in caplog.text
    assert token not in caplog.text

"""Live rooms held in memory by the one API process. See decision 0006.

Updates are applied and relayed without touching the database. A background
thread saves changed rooms. Sockets may run on different event loops (each
test client has its own), so shared state uses threading locks and every
message reaches a socket through its own loop.
"""

import json
import logging
import threading
import time
import uuid
from collections import deque
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any

from fastapi import HTTPException
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app import board
from app.tables import LiveRoom

# Seconds. Patched by tests.
SAVE_AFTER = 1.0
RECHECK_EVERY = 10.0
# Outgoing messages a socket may have waiting before it is dropped.
QUEUE_LIMIT = 256

log = logging.getLogger(__name__)
Key = tuple[uuid.UUID, str, int]
Content = list[board.Element] | str
Message = dict[str, Any]
READ_ONLY = "Read only. Last save restored."
INVALID = "Invalid or oversized edit. Last save restored."


@contextmanager
def open_db() -> Iterator[Session]:
    """Open a database session the way requests do, including test overrides.

    Yields:
        A session, closed afterwards.
    """
    from app.db import get_db
    from app.main import app  # Imported here because main imports this module.

    factory = app.dependency_overrides.get(get_db, get_db)
    with contextmanager(factory)() as db:
        yield db


@dataclass
class Access:
    """The result of an access check for one socket."""

    editable: bool = False
    # Close code when access has ended, None while it lasts.
    code: int | None = None
    # Seconds until a link, cookie, login or read window runs out.
    until: float = float("inf")


class Peer:
    """One socket in a room.

    Args:
        post: Runs a callback on the socket's event loop.
        session_id: The interview.
        owner_id: The interviewer who owns it, filled in by the first check.
        guest: True for the candidate.
        account_id: The staff account, filled in by the first check.
        credential: Digest of the cookie the socket joined with.
        check: Checks access in the database.
    """

    def __init__(
        self,
        post: Callable[..., object],
        *,
        session_id: uuid.UUID,
        owner_id: uuid.UUID | None,
        guest: bool,
        account_id: uuid.UUID | None,
        credential: str,
        check: Callable[[], Access],
    ) -> None:
        self.post = post
        self.session_id, self.owner_id, self.guest = session_id, owner_id, guest
        self.account_id, self.credential, self.check = account_id, credential, check
        self.room: Room | None = None
        self.editable = False
        self.until = float("inf")
        self.outbox: deque[Message] = deque()
        self.closing: int | None = None
        self.wake: Callable[[], None] = lambda: None
        self.checking = threading.Lock()
        # Messages received, and (message count, room seq) for applied ones.
        self.received = 0
        self.marks: deque[tuple[int, int]] = deque()

    def send(self, message: Message) -> None:
        self.post(self._push, message)

    def close(self, code: int) -> None:
        self.post(self._close, code)

    def _push(self, message: Message) -> None:
        if self.closing is not None:
            return
        if len(self.outbox) >= QUEUE_LIMIT:
            # Fell behind. It reconnects and gets the full state.
            self._close(1013)
            return
        self.outbox.append(message)
        self.wake()

    def _close(self, code: int) -> None:
        if self.closing is None:
            self.closing = code
            self.outbox.clear()
            self.wake()


class Room:
    """A board or code box held in memory."""

    def __init__(self, key: Key, content: Content, initial: Content) -> None:
        self.key, self.initial = key, initial
        self.lock = threading.Lock()
        self.saving = threading.Lock()
        self.peers: set[Peer] = set()
        self.seq = self.saved_seq = 0
        self.due: float | None = None
        self.unsaved_since: float | None = None
        self.backoff = 0.0
        self.gone = False
        self.is_board = isinstance(content, list)
        self.text = content if isinstance(content, str) else ""
        self.elements: dict[str, board.Element] = {}
        self.sizes: dict[str, int] = {}
        for e in content if isinstance(content, list) else []:
            self.put(e)
        # What the database held when this room last loaded or saved it.
        self.base: Content = self.content()

    def put(self, element: board.Element) -> None:
        self.elements[element["id"]] = element
        self.sizes[element["id"]] = len(
            json.dumps(element, ensure_ascii=False).encode()
        )

    def content(self) -> Content:
        return list(self.elements.values()) if self.is_board else self.text

    def state(self, editable: bool) -> Message:
        if self.is_board:
            return {"type": "scene", "elements": self.content(), "editable": editable}
        return {"text": self.text, "editable": editable}

    def merge(
        self, changes: list[object]
    ) -> tuple[list[board.Element], list[board.Element]]:
        """Merge a batch by the version rules.

        Returns:
            The accepted elements, and the stored winners for any that lost.

        Raises:
            ValueError: If the batch is invalid or the scene would be too large.
        """
        accepted, lost = [], []
        for e in board.validate(changes):
            old = self.elements.get(e["id"])
            if board.newer(e, old):
                accepted.append(e)
            elif old is not None:
                lost.append(old)
        sizes = {}
        for e in accepted:
            encoded = json.dumps(e, ensure_ascii=False).encode()
            # Postgres JSON cannot store a NUL character.
            if b"\\u0000" in encoded:
                raise ValueError("Invalid text")
            sizes[e["id"]] = len(encoded)
        count = len(self.elements) + sum(i not in self.elements for i in sizes)
        total = sum(self.sizes.values()) + sum(
            size - self.sizes.get(i, 0) for i, size in sizes.items()
        )
        board.check_size(count, total + 2 * max(0, count - 1) + 2)
        for e in accepted:
            self.put(e)
        return accepted, lost


class Hub:
    """Every live room and socket in this process."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.rooms: dict[Key, Room] = {}
        self.gates: dict[Key, threading.Lock] = {}
        self.peers: set[Peer] = set()
        self.paused: dict[uuid.UUID, int] = {}
        self.wakeup = threading.Condition()
        self.saver: threading.Thread | None = None
        self.stopped = False

    # Joining and leaving

    def register(self, peer: Peer) -> None:
        """Make a socket reachable by access pushes, before its first check."""
        with self.lock:
            self.peers.add(peer)

    def join(self, key: Key, load: Callable[[], tuple[Content, Content]]) -> Room:
        """Find a room in memory or load it, once even for concurrent joins."""
        with self.lock:
            gate = self.gates.setdefault(key, threading.Lock())
        with gate:
            with self.lock:
                room = self.rooms.get(key)
            if room is None or room.gone:
                content, initial = load()
                room = Room(key, content, initial)
                with self.lock:
                    self.rooms[key] = room
            return room

    def attach(self, peer: Peer, room: Room) -> bool:
        """Add a socket to a room and send it the full state.

        Returns:
            False if the room was dropped meanwhile, so the caller joins again.
        """
        with room.lock:
            if room.gone:
                return False
            room.peers.add(peer)
            peer.room = room
            peer.send(room.state(peer.editable))
            return True

    def leave(self, peer: Peer) -> None:
        with self.lock:
            self.peers.discard(peer)
        room = peer.room
        if room is None:
            return
        with room.lock:
            room.peers.discard(peer)
            if room.peers or room.gone:
                return
            if room.seq > room.saved_seq:
                room.due = time.monotonic()
        self._wake()
        self._evict(room)

    def _evict(self, room: Room) -> None:
        with self.lock, room.lock:
            if not room.peers and room.seq == room.saved_seq and not room.gone:
                room.gone = True
                if self.rooms.get(room.key) is room:
                    del self.rooms[room.key]

    def _drop(self, room: Room, code: int) -> None:
        """Forget a room and close its sockets so they reload from Postgres."""
        with self.lock, room.lock:
            room.gone = True
            if self.rooms.get(room.key) is room:
                del self.rooms[room.key]
            peers, room.peers = room.peers, set()
        for peer in peers:
            peer.close(code)

    # Updates

    def apply(self, peer: Peer, raw: str) -> None:
        """Validate, merge, acknowledge and relay one message from a socket."""
        room = peer.room
        if room is None:
            return
        try:
            if len(raw.encode()) > 1024**2:
                raise ValueError
            message = json.loads(raw)
            if not isinstance(message, dict):
                raise ValueError
        except (ValueError, RecursionError):
            message = None
        with room.lock:
            peer.received += 1
            if message is None:
                self._reject(peer, room, INVALID)
                return
            if not peer.editable or room.gone or self.paused.get(peer.session_id):
                self._reject(peer, room, READ_ONLY)
                return
            try:
                relay, back = self._update(room, peer, message)
            except (ValueError, RecursionError):
                self._reject(peer, room, INVALID)
                return
            if relay is None:
                peer.send({"ack": peer.received})
                if back:
                    peer.send(back)
                return
            room.seq += 1
            peer.marks.append((peer.received, room.seq))
            now = time.monotonic()
            if room.unsaved_since is None:
                room.unsaved_since = now
            if room.due is None:
                room.due = now + SAVE_AFTER
            peer.send({"ack": peer.received})
            if back:
                peer.send(back)
            for other in room.peers:
                if other is not peer:
                    other.send(relay)
            room.peers = {p for p in room.peers if p.closing is None}
        self._wake()

    def _update(
        self, room: Room, peer: Peer, message: Message
    ) -> tuple[Message | None, Message | None]:
        """Change the room. Returns the relay for others and a reply, if any."""
        if not room.is_board:
            if message == {"type": "reset"}:
                room.text = room.initial if isinstance(room.initial, str) else ""
                relay = {"text": room.text}
                return relay, relay
            text = message.get("text")
            if (
                peer.guest
                and set(message) == {"text"}
                and isinstance(text, str)
                and len(text) <= 100000
                and "\x00" not in text
            ):
                room.text = text
                return {"text": text}, None
            raise ValueError("Invalid code update")
        if set(message) != {"elements"} or not isinstance(message["elements"], list):
            raise ValueError("Invalid board update")
        accepted, lost = room.merge(message["elements"])
        back = {"type": "update", "elements": lost} if lost else None
        if not accepted:
            return None, back
        return {"type": "update", "elements": accepted}, back

    def _reject(self, peer: Peer, room: Room, error: str) -> None:
        peer.send({"error": error})
        peer.send(room.state(peer.editable))

    # Saving

    def _wake(self) -> None:
        with self.wakeup:
            if self.saver is None and not self.stopped:
                self.saver = threading.Thread(target=self._run, daemon=True)
                self.saver.start()
            self.wakeup.notify()

    def _run(self) -> None:
        while True:
            with self.wakeup:
                if self.stopped:
                    return
                with self.lock:
                    due = [r for r in self.rooms.values() if r.due is not None]
                now = time.monotonic()
                ready = [r for r in due if r.due is not None and r.due <= now]
                if not ready:
                    wait = min(
                        (r.due for r in due if r.due is not None), default=now + 60
                    )
                    self.wakeup.wait(max(0.0, wait - now))
                    continue
            for room in ready:
                try:
                    self._save(room)
                except SQLAlchemyError as error:
                    self._failed(room, error)

    def _failed(self, room: Room, error: Exception) -> None:
        log.error("Live room save failed (%s)", type(error).__name__)
        with room.lock:
            room.backoff = min(10.0, max(1.0, room.backoff * 2))
            room.due = time.monotonic() + room.backoff

    def _save(self, room: Room) -> None:
        """Save a room if it changed. Never reports an update saved before commit.

        Raises:
            SQLAlchemyError: If the database write fails.
        """
        with room.saving:
            with room.lock:
                if room.gone or room.seq == room.saved_seq:
                    room.due = None
                    return
                seq, snapshot, base = room.seq, room.content(), room.base
                room.unsaved_since, room.due = None, None
            with open_db() as db:
                outcome, content = store(db, room.key, snapshot, base)
                db.commit()
            if outcome == "missing":
                self._drop(room, 4404)
                return
            if outcome == "conflict":
                self._drop(room, 1012)
                return
            with room.lock:
                room.saved_seq, room.base, room.backoff = seq, content, 0.0
                if room.unsaved_since is not None:
                    room.due = room.unsaved_since + SAVE_AFTER
                # Another process may have saved newer elements during a deploy.
                newer = []
                if isinstance(content, list):
                    newer = [
                        e for e in content if board.newer(e, room.elements.get(e["id"]))
                    ]
                for e in newer:
                    room.put(e)
                for peer in room.peers:
                    count = 0
                    while peer.marks and peer.marks[0][1] <= seq:
                        count = peer.marks.popleft()[0]
                    if count:
                        peer.send({"saved": count})
                    if newer:
                        peer.send({"type": "update", "elements": newer})
            self._evict(room)

    def flush(self, session_id: uuid.UUID) -> None:
        """Save every changed room of an interview now.

        Raises:
            HTTPException: 503 if a save fails, so the caller changes nothing.
        """
        with self.lock:
            rooms = [r for k, r in self.rooms.items() if k[0] == session_id]
        for room in rooms:
            try:
                self._save(room)
            except SQLAlchemyError as error:
                self._failed(room, error)
                raise HTTPException(
                    503,
                    "Couldn't save the latest work, so nothing was changed. Try again.",
                ) from None

    @contextmanager
    def pause(self, session_id: uuid.UUID) -> Iterator[None]:
        """Hold edits, save, run the change, then push the result to sockets.

        Yields:
            Nothing. The caller commits its change inside the block.
        """
        with self.lock:
            self.paused[session_id] = self.paused.get(session_id, 0) + 1
        try:
            self.flush(session_id)
            yield
        finally:
            try:
                self.changed(session=session_id)
            finally:
                with self.lock:
                    self.paused[session_id] -= 1
                    if not self.paused[session_id]:
                        del self.paused[session_id]

    def close(self) -> None:
        """Save everything on shutdown, then stop the saver."""
        with self.lock:
            rooms = list(self.rooms.values())
        for room in rooms:
            try:
                self._save(room)
            except SQLAlchemyError as error:
                log.error(
                    "Live room save failed at shutdown (%s)", type(error).__name__
                )
        self.discard()

    def discard(self) -> None:
        """Stop the saver without saving. For tests and after close."""
        with self.wakeup:
            self.stopped = True
            self.wakeup.notify()

    # Access

    def changed(
        self,
        *,
        session: uuid.UUID | None = None,
        account: uuid.UUID | None = None,
        credential: str | None = None,
    ) -> None:
        """Recheck the sockets an access change affects, after it commits."""
        with self.lock:
            targets = [
                p
                for p in self.peers
                if p.session_id == session
                or (
                    account is not None
                    and (p.owner_id == account or p.account_id == account)
                )
                or (credential is not None and p.credential == credential)
            ]
        for peer in targets:
            self.recheck(peer)

    def recheck(self, peer: Peer) -> Access | None:
        """Check a socket's access and apply the result.

        Returns:
            The access, or None if the database could not be reached.
        """
        with peer.checking:
            if peer.closing is not None:
                return None
            try:
                access = peer.check()
            except SQLAlchemyError as error:
                log.error("Live access check failed (%s)", type(error).__name__)
                return None
            peer.until = access.until
            room = peer.room
            if access.code is not None:
                with self.lock:
                    self.peers.discard(peer)
                if room:
                    with room.lock:
                        room.peers.discard(peer)
                peer.close(access.code)
            elif access.editable != peer.editable:
                if room:
                    with room.lock:
                        peer.editable = access.editable
                        peer.send({"editable": access.editable})
                else:
                    peer.editable = access.editable
            return access


def store(
    db: Session, key: Key, snapshot: Content, base: Content
) -> tuple[str, Content]:
    """Write a room without overwriting newer work from another process.

    Boards merge with the stored scene by the version rules. Code replaces
    only the text this process last loaded or saved.

    Returns:
        "saved" with what is now stored, or "missing" or "conflict".
    """
    row = db.get(LiveRoom, key, with_for_update=True, populate_existing=True)
    if row is None:
        return "missing", snapshot
    if isinstance(snapshot, str):
        if row.content != base:
            return "conflict", snapshot
        row.content = snapshot
        return "saved", snapshot
    stored = row.content if isinstance(row.content, list) else []
    merged = {e["id"]: e for e in stored}
    for e in snapshot:
        if board.newer(e, merged.get(e["id"])):
            merged[e["id"]] = e
    row.content = list(merged.values())
    return "saved", row.content


hub = Hub()

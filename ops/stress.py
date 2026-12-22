"""Stress test the production image on local Docker. Results: docs/ops/capacity.md.

Build the image, then run from the repo root:

    docker build -t minos:stress .
    uv run --project apps/api python ops/stress.py ramp --plan 7
    uv run --project apps/api python ops/stress.py ramp --plan 25
    uv run --project apps/api python ops/stress.py soak --plan 7
    uv run --project apps/api python ops/stress.py recovery --plan 7

Everything runs against a throwaway Postgres container with synthetic data.
Never point this at Render or Neon. Postgres replies are delayed by DB_DELAY
(milliseconds) to match the measured Render to Neon round trip.

Each interview has one interviewer and one candidate, sending the same
messages as the web client: a socket per board and per code box, a stroke
update every frame while drawing, the full code text on every keystroke,
the candidate polling its part every second, interviewer notes saved after
typing pauses, occasional scores, refreshes and part changes. Every third
interview starts with large boards.
"""

import argparse
import asyncio
import json
import multiprocessing as mp
import random
import re
import statistics
import string
import subprocess
import tempfile
import threading
import time
import uuid
from collections import deque
from dataclasses import dataclass
from pathlib import Path

import httpx
import psycopg
from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import ConnectionClosed, WebSocketException

PLANS = {"7": ("0.5", "512m"), "25": ("1", "2g")}
RAMP = [2, 6, 10, 15, 20, 30, *range(40, 201, 10)]
DB_DELAY = 2.5
NETWORK, APP, DB = "minos-stress", "minos-stress-app", "minos-stress-db"
APP_PORT, DB_PORT = 3102, 5434
BASE = f"http://127.0.0.1:{APP_PORT}"
WS_BASE = f"ws://127.0.0.1:{APP_PORT}"
ORIGIN = "https://127.0.0.1:3443"
DB_URL = f"postgresql://postgres@127.0.0.1:{DB_PORT}/minos"
TEMPLATE = ("stress-garden", 1)
PARTS = {"beds": "bed-layout", "water": "rota-query"}
LARGE_ELEMENTS = 1500
STATS = "{{.Name}};{{.CPUPerc}};{{.MemUsage}}"
WORKERS = 8
GRACE = 3.0
LIMIT_MS = 500
clock = time.perf_counter


def docker(*args: str, data: str | None = None, check: bool = True) -> str:
    result = subprocess.run(
        ["docker", *args], check=False, input=data, capture_output=True, text=True
    )
    if check and result.returncode:
        raise RuntimeError(f"docker {args[0]} failed: {result.stderr.strip()}")
    return result.stdout.strip()


# Synthetic Excalidraw elements, shaped like the ones the web client sends.


def element(kind: str, eid: str, version: int, x: float, y: float, **extra) -> dict:
    return {
        "id": eid,
        "type": kind,
        "version": version,
        "versionNonce": random.randrange(2**31),
        "isDeleted": False,
        "x": x,
        "y": y,
        "width": 120.0,
        "height": 60.0,
        "angle": 0,
        "seed": random.randrange(2**31),
        "index": "a" + eid.replace("-", "")[-12:],
        "strokeColor": "#1e1e1e",
        "backgroundColor": "transparent",
        "fillStyle": "solid",
        "strokeWidth": 2,
        "strokeStyle": "solid",
        "roughness": 1,
        "opacity": 100,
        "roundness": {"type": 3} if kind == "rectangle" else None,
        "groupIds": [],
        "frameId": None,
        "boundElements": None,
        "updated": int(time.time() * 1000),
        "link": None,
        "locked": False,
    } | extra


def stroke(points: list[list[float]]) -> dict:
    return {
        "points": points,
        "pressures": [],
        "simulatePressure": True,
        "lastCommittedPoint": None,
    }


def label(text: str) -> dict:
    return {
        "text": text,
        "originalText": text,
        "fontSize": 20,
        "fontFamily": 5,
        "textAlign": "left",
        "verticalAlign": "top",
        "containerId": None,
        "autoResize": True,
        "lineHeight": 1.25,
    }


def large_board() -> list[dict]:
    """A busy, valid board of strokes, boxes and labels, about 1 MB."""
    rng = random.Random(7)
    scene = []
    for n in range(LARGE_ELEMENTS):
        eid = f"seed-{n:05d}"
        x, y = rng.uniform(0, 4000), rng.uniform(0, 3000)
        if n % 3 == 0:
            points = [[i * 3.0, rng.uniform(-20, 20)] for i in range(30)]
            scene.append(element("freedraw", eid, 3, x, y, **stroke(points)))
        elif n % 3 == 1:
            scene.append(element("rectangle", eid, 2, x, y))
        else:
            scene.append(element("text", eid, 4, x, y, **label(f"Plot {n}")))
    return scene


# Load generator. Each worker process runs some interviews on its own loop.


@dataclass
class Edit:
    sid: uuid.UUID
    room: tuple[str, int]
    t0: float
    window: int | None
    text: str | None = None
    version: tuple[str, int] | None = None
    acked: float | None = None
    delivered: float | None = None
    measured: bool = False
    # Sent again after a reconnect because the server had not saved it.
    resent: bool = False
    # Set when the edit cannot be saved: lost, design (rejected after a part
    # change, as the spec requires) or peer_left (the other person left
    # before it arrived, so it is untimed).
    outcome: str = ""


class Stats:
    def __init__(self) -> None:
        self.edits: list[Edit] = []
        self.window: int | None = None
        self.reset()

    def reset(self) -> None:
        self.drops: list[str] = []
        self.errors: list[str] = []
        self.calls = 0
        self.lag = 0.0


class Socket:
    """One live room connection that reconnects and resends like live.tsx.

    The server acknowledges each message as applied with a running count,
    then reports a count as saved after its commit. Unsaved messages survive
    a reconnect and are resent once the full state arrives.
    """

    def __init__(self, person: "Person", part: str, index: int) -> None:
        self.person, self.part, self.index = person, part, index
        self.ws: ClientConnection | None = None
        self.ready = False
        self.editable = False
        self.count = 0
        self.pending: deque[tuple[int, list[Edit]]] = deque()
        self.unsaved: list[tuple[int, dict, list[Edit]]] = []
        self.applied: list[str] = []
        self.stopped = False
        self.reconnects = 0
        self.task = asyncio.create_task(self.run())

    @property
    def room(self) -> tuple[str, int]:
        return (self.part, self.index)

    async def run(self) -> None:
        person = self.person
        role = "candidate" if person.guest else "staff"
        url = f"{WS_BASE}/api/live/{role}/{person.sid}/{self.part}/{self.index}"
        delay = 0.5
        while not self.stopped:
            try:
                async with connect(
                    url,
                    origin=ORIGIN,
                    additional_headers={"Cookie": person.cookie},
                    max_size=16 * 2**20,
                    ping_interval=None,
                    open_timeout=15,
                ) as ws:
                    self.ws, self.count = ws, 0
                    async for raw in ws:
                        self.receive(json.loads(raw))
                        delay = 0.5
                code: int | str | None = ws.close_code
            except ConnectionClosed as error:
                code = error.rcvd.code if error.rcvd else 1006
            except (OSError, WebSocketException, TimeoutError) as error:
                code = type(error).__name__
            self.ws, self.ready, self.editable = None, False, False
            self.pending.clear()
            # Unsaved messages carry over, numbered 0 until they are resent.
            self.unsaved = [(0, payload, edits) for _, payload, edits in self.unsaved]
            if self.stopped:
                return
            # The candidate's old part closes with 4403 after a part change.
            design = (
                code == 4403 and person.guest and self.part != person.interview.current
            )
            person.interview.peer_left(self)
            if design or code in (4400, 4401, 4403, 4404):
                self.give_up("design" if design else "lost")
                if not design:
                    person.stats.drops.append(f"{role} socket closed ({code})")
                return
            person.stats.drops.append(f"{role} socket closed ({code})")
            self.reconnects += 1
            await asyncio.sleep(delay)
            delay = min(10.0, delay * 2)

    def give_up(self, outcome: str) -> None:
        """Mark everything this socket never got saved as lost or rejected."""
        for _, _, edits in self.unsaved:
            for edit in edits:
                if edit.acked is None and not edit.outcome:
                    edit.outcome = outcome
        self.unsaved = []

    def receive(self, message: dict) -> None:
        if "error" in message:
            # A candidate edit that races a part change is rejected by design.
            person = self.person
            design = person.guest and self.part != person.interview.current
            if not design:
                person.stats.errors.append("live: " + message["error"])
            self.give_up("design" if design else "lost")
            self.pending.clear()
            return
        if "ack" in message:
            while self.pending and self.pending[0][0] <= message["ack"]:
                for edit in self.pending.popleft()[1]:
                    edit.acked = edit.acked or clock()
                    if edit.text is not None:
                        self.applied.append(edit.text)
            return
        if "saved" in message:
            saved = [u for u in self.unsaved if u[0] <= message["saved"]]
            self.unsaved = [u for u in self.unsaved if u[0] > message["saved"]]
            if saved and "text" in saved[-1][1]:
                self.applied = [saved[-1][1]["text"]]
            return
        if "editable" in message:
            self.editable = message["editable"]
        full = message.get("type") == "scene" or (
            "text" in message and "editable" in message
        )
        if full:
            self.ready = True
            self.rejoined(message)
        self.person.interview.deliver(self, message)

    def rejoined(self, message: dict) -> None:
        """Resend what the server never saved, by the client's rules."""
        if not self.unsaved:
            if "text" in message and self.person.guest:
                self.person.code[self.part] = message["text"]
            return
        entries, self.unsaved = self.unsaved, []
        edits = [e for _, _, batch in entries for e in batch]
        if "text" in message:
            latest = edits[-1].text or ""
            if latest == message["text"]:
                return
            if message["text"] not in self.applied:
                for edit in edits:
                    edit.outcome = edit.outcome or "lost"
                self.person.code[self.part] = message["text"]
                return
            self.person.code[self.part] = latest
            payload: dict = {"text": latest}
        else:
            latest_elements: dict[str, dict] = {}
            for _, sent, _ in entries:
                for e in sent["elements"]:
                    latest_elements[e["id"]] = e
            payload = {"elements": list(latest_elements.values())}
        for edit in edits:
            edit.resent = True
        asyncio.create_task(self.send(payload, edits, track=False))

    async def send(self, payload: dict, edits: list[Edit], track: bool = True) -> bool:
        if not (self.ws and self.ready and self.editable):
            return False
        self.count += 1
        self.pending.append((self.count, edits))
        self.unsaved.append((self.count, payload, edits))
        if track:
            for edit in edits:
                self.person.interview.track(self, edit)
                self.person.stats.edits.append(edit)
        try:
            await self.ws.send(json.dumps(payload))
        except ConnectionClosed:
            return False
        return True

    async def close(self) -> None:
        # Wait for acks first, like a person pausing before a refresh.
        end = clock() + 10
        while self.pending and self.ws and clock() < end:
            await asyncio.sleep(0.05)
        self.stopped = True
        if self.ws:
            await self.ws.close()
        await asyncio.wait([self.task], timeout=5)
        for _, edits in self.pending:
            for edit in edits:
                edit.outcome = edit.outcome or "lost"
        self.person.interview.peer_left(self)


class Person:
    def __init__(self, interview: "Interview", guest: bool, cookie: str) -> None:
        self.interview, self.guest, self.cookie = interview, guest, cookie
        self.sid, self.stats = interview.sid, interview.stats
        self.sockets: dict[tuple[str, int], Socket] = {}
        self.part: str | None = None
        self.code: dict[str, str] = {}
        self.drawn = 0

    async def http(self, method: str, path: str, body: dict | None = None) -> dict:
        self.stats.calls += 1
        name = f"{method} {path.split('/')[1] if path.startswith('/api') else path}"
        try:
            response = await self.interview.client.request(
                method,
                BASE + path,
                json=body,
                headers={"Cookie": self.cookie, "Origin": ORIGIN},
            )
        except httpx.HTTPError as error:
            self.stats.errors.append(f"{name}: {type(error).__name__}")
            return {}
        if response.status_code >= 400:
            self.stats.errors.append(f"{name}: {response.status_code}")
            return {}
        if "json" in response.headers.get("content-type", ""):
            return response.json()
        return {}

    def open(self, part: str) -> None:
        self.part = part
        for index in (-1, 0):
            self.sockets[(part, index)] = Socket(self, part, index)

    async def close_all(self) -> None:
        await asyncio.gather(*(s.close() for s in self.sockets.values()))
        self.sockets.clear()

    async def draw(self) -> None:
        socket = self.sockets.get((self.part or "", -1))
        if not socket or not socket.editable:
            return
        self.drawn += 1
        eid = f"{'c' if self.guest else 'i'}-{self.sid.hex[:8]}-{self.drawn}"
        x, y = random.uniform(0, 1600), random.uniform(0, 900)
        kind = random.choices(["freedraw", "rectangle", "arrow", "text"], [5, 2, 2, 1])
        frames: list[tuple[dict, float]] = []
        if kind[0] == "text":
            text = "".join(random.choices(string.ascii_lowercase + " ", k=12))
            frames = [(label(text[: n + 1]), 0.2) for n in range(len(text))]
        else:
            # Excalidraw sends a new version on every animation frame.
            points = [[0.0, 0.0]]
            for _ in range(int(random.uniform(0.3, 1.5) * 60)):
                points = [*points, [points[-1][0] + 4, random.uniform(-30, 30)]]
                frames.append(
                    ({} if kind[0] == "rectangle" else stroke(points), 1 / 60)
                )
        # The client sends at most every 50 ms, and always the final frame.
        due = sent = clock()
        for version, (extra, pause) in enumerate(frames, start=1):
            if version == len(frames) or clock() - sent >= 0.05:
                item = element(kind[0], eid, version, x, y, **extra)
                edit = Edit(
                    self.sid,
                    socket.room,
                    clock(),
                    self.stats.window,
                    version=(eid, version),
                )
                if not await socket.send({"elements": [item]}, [edit]):
                    return
                sent = clock()
            due += pause
            await asyncio.sleep(max(0.0, due - clock()))

    async def type_code(self) -> None:
        socket = self.sockets.get((self.part or "", 0))
        if not socket or not socket.editable or not self.part:
            return
        text = self.code.get(self.part, "")
        for _ in range(random.randint(5, 40)):
            if len(text) >= 6000:
                return
            text += random.choice(string.ascii_lowercase + " ,_\n")
            self.code[self.part] = text
            edit = Edit(self.sid, socket.room, clock(), self.stats.window, text=text)
            if not await socket.send({"text": text}, [edit]):
                return
            await asyncio.sleep(random.uniform(0.12, 0.3))


def schedule(**first: float) -> dict[str, float]:
    return {name: clock() + random.uniform(0, delay) for name, delay in first.items()}


class Interview:
    def __init__(self, client: httpx.AsyncClient, stats: Stats, sid: uuid.UUID) -> None:
        self.client, self.stats, self.sid = client, stats, sid
        self.current = "beds"
        self.waiting: dict[tuple[str, int, bool], list[Edit]] = {}
        self.tasks: list[asyncio.Task] = []
        self.interviewer: Person
        self.candidate: Person

    def people(self) -> list[Person]:
        return [self.interviewer, self.candidate]

    def track(self, socket: Socket, edit: Edit) -> None:
        # Time delivery only when the other person is already watching.
        other = (
            self.candidate if socket.person is self.interviewer else self.interviewer
        )
        peer = other.sockets.get(socket.room)
        if peer and peer.ready:
            edit.measured = True
            self.waiting.setdefault((*socket.room, other.guest), []).append(edit)

    def deliver(self, socket: Socket, message: dict) -> None:
        key = (*socket.room, socket.person.guest)
        waiting = self.waiting.get(key)
        if not waiting:
            return
        now = clock()
        if "text" in message:
            size = len(message["text"])
            for edit in waiting:
                if edit.text is not None and len(edit.text) <= size:
                    edit.delivered = now
        else:
            seen = {e["id"]: e["version"] for e in message["elements"]}
            for edit in waiting:
                if edit.version and seen.get(edit.version[0], 0) >= edit.version[1]:
                    edit.delivered = now
        self.waiting[key] = [e for e in waiting if e.delivered is None]

    def peer_left(self, socket: Socket) -> None:
        for edit in self.waiting.pop((*socket.room, socket.person.guest), []):
            if not edit.outcome:
                edit.outcome = "peer_left"

    def sockets(self) -> list[Socket]:
        return [s for p in self.people() for s in p.sockets.values()]

    async def page(self, person: Person, page: str, api: str) -> dict:
        await person.http("GET", page)
        return await person.http("GET", api)

    async def interviewer_loop(self) -> None:
        me = self.interviewer
        notes = {part: "" for part in PARTS}
        due = schedule(draw=40, notes=20, part=360, refresh=900, me=60)
        due["part"] += 180
        due["refresh"] += 300
        while True:
            action = min(due, key=due.__getitem__)
            await asyncio.sleep(max(0.0, due[action] - clock()))
            path = f"/api/sessions/{self.sid}"
            if action == "draw":
                await me.draw()
                due[action] = clock() + random.uniform(15, 45)
            elif action == "notes":
                # Type a burst, then the console saves 500 ms after it stops.
                burst = random.randint(10, 40)
                await asyncio.sleep(burst * 0.2 + 0.5)
                notes[self.current] += "".join(random.choices("abcdefgh ", k=burst))
                body = {"text": notes[self.current]}
                await me.http("PUT", f"{path}/notes/{self.current}", body)
                if random.random() < 0.2:
                    body = {"level": random.randint(1, 3), "evidence": "synthetic"}
                    await me.http("PUT", f"{path}/scores/{PARTS[self.current]}", body)
                due[action] = clock() + random.uniform(8, 25)
            elif action == "part":
                await me.close_all()
                target = "water" if self.current == "beds" else "beds"
                self.current = target
                await me.http("PUT", f"{path}/current", {"section_id": target})
                me.open(target)
                due[action] = clock() + random.uniform(180, 360)
            elif action == "refresh":
                await me.close_all()
                await self.page(me, f"/s/{self.sid}", path)
                me.open(self.current)
                due[action] = clock() + random.uniform(300, 900)
            else:
                await me.http("GET", "/api/auth/me")
                due[action] = clock() + 60

    async def candidate_poll(self) -> None:
        me = self.candidate
        while True:
            view = await me.http("GET", f"/api/candidate/{self.sid}")
            part = (view.get("section") or {}).get("id")
            if part and part != me.part:
                await me.close_all()
                me.open(part)
            await asyncio.sleep(1)

    async def candidate_loop(self) -> None:
        me = self.candidate
        due = schedule(draw=10, type=10, refresh=900)
        due["refresh"] += 300
        while True:
            action = min(due, key=due.__getitem__)
            await asyncio.sleep(max(0.0, due[action] - clock()))
            if action == "draw":
                await me.draw()
                due[action] = clock() + random.uniform(4, 12)
            elif action == "type":
                await me.type_code()
                due[action] = clock() + random.uniform(4, 15)
            else:
                self.tasks[1].cancel()
                await asyncio.wait([self.tasks[1]])
                await me.close_all()
                me.part = None
                await self.page(me, f"/c/{self.sid}", f"/api/candidate/{self.sid}")
                self.tasks[1] = asyncio.create_task(self.candidate_poll())
                due[action] = clock() + random.uniform(300, 900)

    def start(self) -> None:
        self.interviewer.open(self.current)
        self.tasks = [
            asyncio.create_task(self.interviewer_loop()),
            asyncio.create_task(self.candidate_poll()),
        ]
        self.tasks.append(asyncio.create_task(self.candidate_loop()))


def seed_large(sid: uuid.UUID, scene: str) -> None:
    with psycopg.connect(DB_URL) as db:
        db.execute(
            "UPDATE live_rooms SET content = %s::jsonb "
            "WHERE session_id = %s AND material_index = -1",
            (scene, sid),
        )


async def create_interview(
    client: httpx.AsyncClient, stats: Stats, cycle: str, spec: tuple
) -> Interview:
    token, number, large = spec
    headers = {"Cookie": f"minos={token}", "Origin": ORIGIN}
    body = {
        "cycle_id": cycle,
        "template_id": TEMPLATE[0],
        "template_version": TEMPLATE[1],
        "format": "60",
        "candidate_name": f"Synthetic Candidate {number}",
    }
    response = await client.post(BASE + "/api/sessions", json=body, headers=headers)
    response.raise_for_status()
    sid = uuid.UUID(response.json()["id"])
    if large:
        await asyncio.to_thread(seed_large, sid, json.dumps(large_board()))
    link = await client.post(
        f"{BASE}/api/sessions/{sid}/candidate-link", headers=headers
    )
    link.raise_for_status()
    secret = link.json()["url"].split("#", 1)[1]
    redeem = await client.post(
        f"{BASE}/api/candidate/{sid}",
        json={"token": secret},
        headers={"Origin": ORIGIN},
    )
    redeem.raise_for_status()
    grant = re.search(rf"candidate_{sid}=([^;]+)", redeem.headers["set-cookie"])
    if not grant:
        raise RuntimeError("No candidate cookie")
    interview = Interview(client, stats, sid)
    interview.interviewer = Person(interview, False, f"minos={token}")
    interview.candidate = Person(interview, True, f"candidate_{sid}={grant.group(1)}")
    interview.start()
    return interview


def summarize(stats: Stats, window: int) -> dict:
    now = clock()
    delays: list[float] = []
    typing: list[float] = []
    acks: list[float] = []
    counts = {"sent": 0, "lost": 0, "design": 0, "resent": 0, "unsaved": 0}
    for edit in stats.edits:
        if edit.window != window:
            continue
        counts["sent"] += 1
        if edit.measured and edit.outcome != "peer_left":
            # Undelivered edits count with the time waited so far.
            delays.append(((edit.delivered or now) - edit.t0) * 1000)
            if edit.text is not None:
                typing.append(delays[-1])
        if edit.acked:
            acks.append((edit.acked - edit.t0) * 1000)
        counts["resent"] += edit.resent
        if edit.outcome in counts:
            counts[edit.outcome] += 1
        elif edit.acked is None and not edit.outcome:
            counts["unsaved"] += 1
    return {
        "delays": delays,
        "typing_delays": typing,
        "ack_delays": acks,
        "sent": counts["sent"],
        "lost": counts["lost"],
        "unsaved_after_3s": counts["unsaved"],
        "rejected_after_part_change": counts["design"],
        "resent_after_reconnect": counts["resent"],
        "drops": stats.drops,
        "errors": stats.errors,
        "calls": stats.calls,
        "client_lag_ms": stats.lag * 1000,
    }


def remember_acked(edits: list[Edit], acked: dict, before: float) -> None:
    """Note edits applied before a time, by which Postgres must have them.

    The server saves within about a second of applying, so edits applied in
    the last few seconds are checked next time instead.
    """
    for edit in edits:
        if edit.acked is None or edit.acked >= before:
            continue
        key = (edit.sid, *edit.room)
        if edit.text is not None:
            if len(edit.text) > len(acked.get(key, "")):
                acked[key] = edit.text
        elif edit.version:
            versions = acked.setdefault(key, {})
            eid, version = edit.version
            versions[eid] = max(versions.get(eid, 0), version)


def missing_in_db(sids: list[uuid.UUID], acked: dict) -> int:
    """Count acknowledged edits that Postgres no longer has."""
    if not sids:
        return 0
    with psycopg.connect(DB_URL) as db:
        rows = db.execute(
            "SELECT session_id, section_id, material_index, content FROM live_rooms "
            "WHERE session_id = ANY(%s)",
            (sids,),
        ).fetchall()
    stored = {(r[0], r[1], r[2]): r[3] for r in rows}
    missing = 0
    for key, want in acked.items():
        have = stored.get(key)
        if isinstance(want, str):
            missing += not (isinstance(have, str) and have.startswith(want))
        else:
            versions = {e["id"]: e["version"] for e in have or []}
            missing += sum(versions.get(i, 0) < v for i, v in want.items())
    return missing


async def worker_async(inbox: mp.Queue, outbox: mp.Queue, cycle: str) -> None:
    loop = asyncio.get_running_loop()
    stats = Stats()
    interviews: list[Interview] = []
    acked: dict = {}
    limits = httpx.Limits(max_connections=400, max_keepalive_connections=100)

    async def lag() -> None:
        while True:
            before = clock()
            await asyncio.sleep(0.05)
            stats.lag = max(stats.lag, clock() - before - 0.05)

    lag_task = asyncio.create_task(lag())
    async with httpx.AsyncClient(timeout=15, limits=limits) as client:
        while True:
            command, *args = await loop.run_in_executor(None, inbox.get)
            if command == "add":
                failures = []
                for spec in args[0]:
                    try:
                        interviews.append(
                            await create_interview(client, stats, cycle, spec)
                        )
                    except (httpx.HTTPError, RuntimeError) as error:
                        failures.append(f"setup: {error!r}"[:200])
                outbox.put(("added", failures))
            elif command == "window":
                stats.window = args[0]
                stats.reset()
            elif command == "end":
                window, stats.window = stats.window, None
                await asyncio.sleep(GRACE)
                before = clock() - GRACE
                remember_acked(stats.edits, acked, before)
                result = summarize(stats, window)
                stats.edits = [e for e in stats.edits if e.acked and e.acked >= before]
                sids = [i.sid for i in interviews]
                result["lost_in_db"] = await asyncio.to_thread(
                    missing_in_db, sids, acked
                )
                outbox.put(("stats", result))
            elif command == "status":
                sockets = [s for i in interviews for s in i.sockets()]
                ready = sum(s.ready for s in sockets)
                reconnects = sum(s.reconnects for s in sockets)
                outbox.put(("status", ready, len(sockets), reconnects))
            elif command == "stop":
                lag_task.cancel()
                for task in [t for i in interviews for t in i.tasks]:
                    task.cancel()
                outbox.put(("stopped",))
                return


def worker(inbox: mp.Queue, outbox: mp.Queue, cycle: str) -> None:
    asyncio.run(worker_async(inbox, outbox, cycle))


class Load:
    """Spreads interviews over worker processes so the client never saturates."""

    def __init__(self, cycle: str, tokens: list[str], large_every: int = 3) -> None:
        self.large_every = large_every
        self.tokens = tokens
        self.count = 0
        self.window = 0
        self.outbox: mp.Queue = mp.Queue()
        self.inboxes: list[mp.Queue] = [mp.Queue() for _ in range(WORKERS)]
        self.procs = [
            mp.Process(target=worker, args=(inbox, self.outbox, cycle), daemon=True)
            for inbox in self.inboxes
        ]
        for proc in self.procs:
            proc.start()

    def broadcast(self, *message) -> None:
        for inbox in self.inboxes:
            inbox.put(message)

    def collect(self, kind: str, timeout: float = 900) -> list:
        replies = [self.outbox.get(timeout=timeout) for _ in self.inboxes]
        assert all(r[0] == kind for r in replies), replies
        return replies

    def grow(self, total: int) -> list[str]:
        batches: list[list] = [[] for _ in self.inboxes]
        for number in range(self.count, total):
            large = number % self.large_every == self.large_every - 1
            spec = (self.tokens[number], number + 1, large)
            batches[number % WORKERS].append(spec)
        self.count = max(self.count, total)
        for inbox, batch in zip(self.inboxes, batches, strict=True):
            inbox.put(("add", batch))
        return [f for reply in self.collect("added") for f in reply[1]]

    def begin(self) -> None:
        self.window += 1
        self.broadcast("window", self.window)

    def end(self) -> dict:
        self.broadcast("end")
        merged: dict = {}
        for _, result in self.collect("stats"):
            for key, value in result.items():
                if key == "client_lag_ms":
                    merged[key] = max(merged.get(key, 0), value)
                elif isinstance(value, list):
                    merged[key] = merged.get(key, []) + value
                else:
                    merged[key] = merged.get(key, 0) + value
        return merged

    def status(self) -> tuple[int, int, int]:
        self.broadcast("status")
        replies = self.collect("status")
        return tuple(sum(r[n] for r in replies) for n in (1, 2, 3))  # type: ignore[return-value]

    def stop(self) -> None:
        self.broadcast("stop")
        try:
            self.collect("stopped", timeout=30)
        finally:
            for proc in self.procs:
                proc.kill()


# Containers and metrics, in the main process.


class Stack:
    def __init__(self, plan: str, delay: float) -> None:
        self.cpus, self.memory = PLANS[plan]
        self.delay = delay
        self.started_at = ""

    def up(self) -> None:
        self.down()
        docker("network", "create", NETWORK)
        docker(
            "run", "-d", "--name", DB, "--network", NETWORK, "--network-alias", "db",
            "-p", f"127.0.0.1:{DB_PORT}:5432",
            "-e", "POSTGRES_HOST_AUTH_METHOD=trust", "-e", "POSTGRES_DB=minos",
            "postgres:18-alpine", "-c", "shared_preload_libraries=pg_stat_statements",
        )  # fmt: skip
        psql = ["exec", DB, "psql", "-U", "postgres", "-d", "minos", "-c"]
        for _ in range(60):
            if docker(*psql, "SELECT 1", check=False):
                break
            time.sleep(1)
        docker(*psql, "CREATE EXTENSION pg_stat_statements")
        # Delay every packet Postgres sends, so each query round trip from
        # the app costs the measured Render to Neon time.
        netem = f"tc qdisc add dev eth0 root netem delay {self.delay}ms"
        docker(
            "run", "--rm", "--network", f"container:{DB}", "--cap-add", "NET_ADMIN",
            "alpine:3.22", "sh", "-ec", "apk add -q iproute2-tc && " + netem,
        )  # fmt: skip
        docker(
            "run", "-d", "--name", APP, "--network", NETWORK,
            "--cpus", self.cpus, "--memory", self.memory, "--memory-swap", self.memory,
            "-p", f"127.0.0.1:{APP_PORT}:10000",
            "-e", "DATABASE_URL=postgresql+psycopg://postgres@db:5432/minos",
            "-e", "APP_ORIGIN=" + ORIGIN,
            "-e", "GOOGLE_CLIENT_ID=fixture", "-e", "GOOGLE_CLIENT_SECRET=fixture",
            "minos:stress",
        )  # fmt: skip
        self.wait_healthy()
        self.started_at = self.state()["started"]

    def wait_healthy(self) -> None:
        for _ in range(180):
            try:
                if httpx.get(BASE + "/api/health", timeout=2).status_code == 200:
                    return
            except httpx.HTTPError:
                pass
            time.sleep(1)
        raise RuntimeError("App never became healthy")

    def state(self) -> dict:
        fields = "{{.State.Running}} {{.State.StartedAt}} {{.State.OOMKilled}}"
        out = docker("inspect", "-f", fields, APP, check=False).split()
        running, started, oom = (out + ["?"] * 3)[:3]
        return {"running": running, "started": started, "oom": oom}

    def seed(self, count: int) -> tuple[str, list[str]]:
        """Import the template and sign in a Chief plus `count` interviewers."""
        docker("exec", APP, "mkdir", "-p", "/tmp/stress")
        docker("cp", "ops/stress-template.json", APP + ":/tmp/stress/")
        docker("exec", APP, "python", "-m", "app.template_import", "/tmp/stress")
        script = f"""
from app.auth import login
from app.clock import now
from app.db import engine
from app.tables import Account
from sqlalchemy.orm import Session
with Session(engine()) as db:
    tokens = []
    for n in range({count + 1}):
        role = "Chief" if n == 0 else "Interviewer"
        staff = Account(email=f"staff{{n}}@example.org", subject=f"s{{n}}", role=role)
        db.add(staff)
        db.flush()
        tokens.append(login(db, staff, now()))
    db.commit()
    print(" ".join(tokens))
"""
        tokens = docker("exec", "-i", APP, "python", "-", data=script).split()
        response = httpx.post(
            BASE + "/api/cycles",
            json={"name": "Stress cycle"},
            headers={"Cookie": f"minos={tokens[0]}", "Origin": ORIGIN},
            timeout=15,
        )
        response.raise_for_status()
        return response.json()["id"], tokens[1:]

    def down(self) -> None:
        for name in (APP, DB):
            docker("rm", "-fv", name, check=False)
        docker("network", "rm", NETWORK, check=False)


class Monitor(threading.Thread):
    """Samples container CPU and memory, and Postgres activity, every second."""

    def __init__(self, cpus: str) -> None:
        super().__init__(daemon=True)
        self.limit = float(cpus)
        self.samples: list[dict] = []
        self.done = threading.Event()
        self.lock = threading.Lock()

    def add(self, sample: dict) -> None:
        with self.lock:
            self.samples.append({"t": time.time(), **sample})

    def run(self) -> None:
        threading.Thread(target=self.database, daemon=True).start()
        units = {"GiB": 1024.0, "MiB": 1.0, "KiB": 1 / 1024, "B": 1 / 2**20}
        stream = subprocess.Popen(
            ["docker", "stats", "--format", STATS, APP, DB],
            stdout=subprocess.PIPE, text=True,
        )  # fmt: skip
        assert stream.stdout
        for line in stream.stdout:
            if self.done.is_set():
                stream.kill()
                return
            parts = re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", line).strip().split(";")
            match = re.match(r"([0-9.]+)([A-Za-z]+)", parts[-1].split("/")[0].strip())
            if len(parts) != 3 or not match or not parts[1].rstrip("%"):
                continue
            who = "app" if parts[0] == APP else "db"
            mem = float(match.group(1)) * units.get(match.group(2), 1.0)
            self.add({"who": who, "cpu": float(parts[1].rstrip("%")), "mem": mem})

    def database(self) -> None:
        # Our own queries mention pg_stat, so they are left out of the counts.
        query = """
            SELECT (SELECT count(*) FROM pg_stat_activity
                    WHERE backend_type = 'client backend' AND pid <> pg_backend_pid()),
                   (SELECT sum(calls) FROM pg_stat_statements
                    WHERE query NOT LIKE '%pg_stat%')
        """
        while not self.done.is_set():
            try:
                with psycopg.connect(DB_URL, autocommit=True) as db:
                    while not self.done.is_set():
                        row = db.execute(query).fetchone() or (0, 0)
                        self.add(
                            {"who": "pg", "conns": row[0], "calls": float(row[1] or 0)}
                        )
                        time.sleep(1)
            except psycopg.Error:
                time.sleep(1)

    def window(self, start: float, end: float) -> dict:
        with self.lock:
            rows = [s for s in self.samples if start <= s["t"] <= end]
        app = [s for s in rows if s["who"] == "app"]
        db = [s for s in rows if s["who"] == "db"]
        pg = [s for s in rows if s["who"] == "pg"]
        cpu = [s["cpu"] / self.limit for s in app]
        span = pg[-1]["t"] - pg[0]["t"] if len(pg) > 1 else 0
        return {
            "cpu_avg": statistics.fmean(cpu) if cpu else 0,
            "cpu_p95": percentile(cpu, 95),
            "mem_peak": max((s["mem"] for s in app), default=0),
            "mem_min": min((s["mem"] for s in app), default=0),
            "mem_end": app[-1]["mem"] if app else 0,
            "db_cpu_avg": statistics.fmean(s["cpu"] for s in db) if db else 0,
            "qps": (pg[-1]["calls"] - pg[0]["calls"]) / span if span else 0,
            "conns_peak": max((s["conns"] for s in pg), default=0),
        }


def percentile(values: list[float], p: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(len(ordered) * p / 100))] if ordered else 0


def log_errors(since: float) -> list[str]:
    stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(since))
    logs = subprocess.run(
        ["docker", "logs", "--since", stamp, APP],
        check=False,
        capture_output=True,
        text=True,
    )
    pattern = r"Error|Exception|Traceback|Killed|exited"
    lines = (logs.stdout + logs.stderr).splitlines()
    return [line.strip()[:160] for line in lines if re.search(pattern, line)]


def finish(result: dict, stack: Stack, monitor: Monitor, start: float) -> dict:
    delays = result.pop("delays", [])
    typing = result.pop("typing_delays", [])
    acks = result.pop("ack_delays", [])
    state = stack.state()
    result |= monitor.window(start, time.time())
    result |= {
        "timed_edits": len(delays),
        "p50_ms": percentile(delays, 50),
        "p95_ms": percentile(delays, 95),
        "worst_ms": max(delays, default=0),
        "typing_p95_ms": percentile(typing, 95),
        "ack_p95_ms": percentile(acks, 95),
        "restarted": state["running"] != "true"
        or state["started"] != stack.started_at
        or state["oom"] == "true",
        "log_errors": log_errors(start),
    }
    return result


def measure(
    stack: Stack, monitor: Monitor, load: Load, minutes: float, label: str
) -> dict:
    start = time.time()
    load.begin()
    time.sleep(minutes * 60)
    result = finish(load.end(), stack, monitor, start)
    result |= {"label": label, "interviews": load.count}
    result["passed"] = result["p95_ms"] <= LIMIT_MS and not hard_failure(result)
    return result


def hard_failure(result: dict) -> bool:
    return bool(
        result["lost"]
        or result["lost_in_db"]
        or result["drops"]
        or result["errors"]
        or result["restarted"]
    )


def recovery(stack: Stack, monitor: Monitor, load: Load) -> dict:
    """Restart the app mid-interview and wait for every socket to come back."""
    start = time.time()
    load.begin()
    time.sleep(60)
    before = load.status()
    at = clock()
    docker("restart", "-t", "5", APP)
    stack.wait_healthy()
    healthy = clock() - at
    stack.started_at = stack.state()["started"]
    back = None
    while clock() - at < 180:
        ready, total, _ = load.status()
        if ready == total == before[1]:
            back = clock() - at
            break
        time.sleep(0.5)
    time.sleep(60)
    result = finish(load.end(), stack, monitor, start)
    after = load.status()
    result |= {
        "label": "recovery",
        "interviews": load.count,
        "sockets": before[1],
        "sockets_ready_after": after[0],
        "healthy_after_s": healthy,
        "all_reconnected_after_s": back,
        "reconnects": after[2],
    }
    result["passed"] = (
        back is not None and not result["lost"] and not result["lost_in_db"]
    )
    return result


def show(result: dict) -> None:
    brief = {
        k: round(v, 1) if isinstance(v, float) else v
        for k, v in result.items()
        if not isinstance(v, list)
    }
    for key in ("drops", "errors", "log_errors"):
        values = result.get(key, [])
        brief[key] = {v: values.count(v) for v in sorted(set(values))[:6]}
    print(json.dumps(brief), flush=True)


def run(args: argparse.Namespace) -> None:
    out = Path(args.out or tempfile.mkdtemp(prefix="minos-stress-"))
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"{args.mode}-plan{args.plan}.jsonl"
    print(f"Writing {path}", flush=True)

    idle = 0.0

    def save(result: dict) -> None:
        # Memory each interview adds on top of the idle app.
        result["mem_idle"] = idle
        result["mem_per_interview"] = (result["mem_peak"] - idle) / result["interviews"]
        show(result)
        with path.open("a") as f:
            f.write(json.dumps(result) + "\n")

    stack = Stack(args.plan, args.db_delay)
    stack.up()
    monitor = Monitor(stack.cpus)
    monitor.start()
    load = None
    try:
        cycle, tokens = stack.seed(max(RAMP))
        load = Load(cycle, tokens, args.large_every)
        # Let seeding finish, then take the quietest sample as idle memory.
        time.sleep(15)
        idle = monitor.window(time.time() - 10, time.time())["mem_min"]
        print(json.dumps({"idle_mem_mib": idle}), flush=True)
        if args.mode == "ramp":
            for target in RAMP:
                failures = load.grow(target)
                time.sleep(20)
                result = measure(
                    stack, monitor, load, args.minutes, f"{target} interviews"
                )
                result["errors"] += failures
                result["passed"] = result["passed"] and not failures
                save(result)
                # Keep climbing past slow steps to find what breaks first.
                if result["p95_ms"] > 10000 or hard_failure(result):
                    break
        elif args.mode == "soak":
            load.grow(args.interviews)
            time.sleep(20)
            for n in range(round(args.soak_minutes / args.minutes)):
                save(measure(stack, monitor, load, args.minutes, f"soak {n + 1}"))
        else:
            load.grow(args.interviews)
            time.sleep(60)
            save(recovery(stack, monitor, load))
    finally:
        if load:
            load.stop()
        monitor.done.set()
        stack.down()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("mode", choices=["ramp", "soak", "recovery"])
    parser.add_argument("--plan", choices=PLANS, default="7")
    parser.add_argument("--minutes", type=float, default=5, help="per step or window")
    parser.add_argument("--interviews", type=int, default=10, help="soak and recovery")
    parser.add_argument(
        "--db-delay", type=float, default=DB_DELAY, help="ms per round trip"
    )
    parser.add_argument("--soak-minutes", type=float, default=60)
    parser.add_argument(
        "--large-every", type=int, default=3, help="1 gives all interviews large boards"
    )
    parser.add_argument("--out", help="results folder, a new temp folder by default")
    run(parser.parse_args())


if __name__ == "__main__":
    main()

"""Live sockets for boards and code. Rooms live in memory, see app.rooms."""

import asyncio
import json
import uuid
from typing import Literal

from fastapi import APIRouter, HTTPException, WebSocket
from starlette.concurrency import run_in_threadpool

from app import board, policy, rooms
from app.clock import now
from app.sessions import section_of, snapshot
from app.tables import InterviewSessionRecord, LiveRoom
from app.template import Section

router = APIRouter()


def initial(part: Section, index: int) -> rooms.Content:
    if index == -1 and part.type == "whiteboard":
        return board.starting_scene(part.starting_scene)
    if 0 <= index < len(part.materials):
        material = part.materials[index]
        if material.editable and material.audience != "interviewer":
            return material.content or ""
    raise HTTPException(404, "No shared room")


@router.websocket("/live/{role}/{sid}/{part}/{index}")
async def live(
    ws: WebSocket,
    role: Literal["candidate", "staff"],
    sid: uuid.UUID,
    part: str,
    index: int,
) -> None:
    guest = role == "candidate"
    cookie = ws.cookies.get(f"candidate_{sid}" if guest else "minos", "")
    clock = ws.app.dependency_overrides.get(now, now)
    key = (sid, part, index)
    loop = asyncio.get_running_loop()

    def check() -> rooms.Access:
        with rooms.open_db() as db:
            try:
                at = clock()
                item, edit, ends = policy.live_access(ws, db, at, sid, part, guest)
                initial(section_of(snapshot(item), part), index)
                peer.owner_id = item.interviewer_id
                if not guest:
                    peer.account_id = db.info["actor"].id
                return rooms.Access(edit, None, (ends - at).total_seconds())
            except HTTPException as error:
                return rooms.Access(code=4401 if error.status_code == 401 else 4403)
            finally:
                db.rollback()

    def load() -> tuple[rooms.Content, rooms.Content]:
        with rooms.open_db() as db:
            item = db.get(InterviewSessionRecord, sid)
            if item is None:
                raise HTTPException(404, "No such session")
            first = initial(section_of(snapshot(item), part), index)
            row = db.get(LiveRoom, key)
            if row is None:
                row = LiveRoom(
                    session_id=sid, section_id=part, material_index=index, content=first
                )
                db.add(row)
                db.commit()
            return row.content, first

    peer = rooms.Peer(
        loop.call_soon_threadsafe,
        session_id=sid,
        owner_id=None,
        guest=guest,
        account_id=None,
        credential=policy.digest(cookie),
        check=check,
    )
    await ws.accept()
    # Register before the first check, so a change that commits during the
    # join is pushed to this socket once the check finishes.
    rooms.hub.register(peer)
    tasks: list[asyncio.Task[None]] = []
    try:
        access = await run_in_threadpool(rooms.hub.recheck, peer)
        if access is None or access.code is not None:
            await ws.close(access.code if access and access.code else 1011)
            return
        while True:
            room = await run_in_threadpool(rooms.hub.join, key, load)
            if rooms.hub.attach(peer, room):
                break
        wake = asyncio.Event()
        peer.wake = wake.set
        tasks = [
            asyncio.create_task(send(ws, peer, wake)),
            asyncio.create_task(watch(peer)),
        ]
        while True:
            receiving = asyncio.ensure_future(ws.receive())
            done, _ = await asyncio.wait(
                [receiving, tasks[0]], return_when=asyncio.FIRST_COMPLETED
            )
            if receiving not in done:
                receiving.cancel()
                return
            message = receiving.result()
            if message["type"] == "websocket.disconnect":
                return
            text = message.get("text")
            # Binary input is refused like any other malformed message.
            rooms.hub.apply(peer, text if text is not None else "")
    finally:
        for task in tasks:
            task.cancel()
        rooms.hub.leave(peer)


async def send(ws: WebSocket, peer: rooms.Peer, wake: asyncio.Event) -> None:
    """Drain the socket's queue, then close it if the hub asked to."""
    # Anything queued, or a close pushed during the join, goes out at once.
    if peer.outbox or peer.closing is not None:
        wake.set()
    while True:
        await wake.wait()
        wake.clear()
        while peer.outbox:
            await ws.send_text(json.dumps(peer.outbox.popleft(), ensure_ascii=False))
        if peer.closing is not None:
            await ws.close(peer.closing)
            return


async def watch(peer: rooms.Peer) -> None:
    """Recheck access at deadlines and every RECHECK_EVERY seconds as a backup."""
    while True:
        await asyncio.sleep(max(0.05, min(rooms.RECHECK_EVERY, peer.until)))
        await run_in_threadpool(rooms.hub.recheck, peer)

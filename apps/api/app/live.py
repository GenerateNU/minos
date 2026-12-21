"""Session-scoped live work. Postgres owns the latest committed state."""

import asyncio
import json
import uuid
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect
from starlette.concurrency import run_in_threadpool

from app import board, policy
from app.clock import now
from app.sessions import section_of, snapshot
from app.tables import LiveRoom
from app.template import Section

router = APIRouter()
Content = list[board.Element] | str


class FrozenRoom(Exception):
    """The viewer still has read access, but editing has ended."""


def initial(part: Section, index: int) -> Content:
    if index == -1 and part.type == "whiteboard":
        return board.starting_scene(part.starting_scene)
    if 0 <= index < len(part.materials):
        material = part.materials[index]
        if material.editable and material.audience != "interviewer":
            return material.content or ""
    raise HTTPException(404, "No shared room")


def update(raw: str, saved: Content, guest: bool, part: Section, index: int) -> Content:
    if len(raw.encode()) > 1024**2:
        raise ValueError
    message = json.loads(raw)
    if not isinstance(message, dict):
        raise ValueError
    if isinstance(saved, str):
        if message == {"type": "reset"}:
            return initial(part, index)
        text = message.get("text")
        if (
            guest
            and set(message) == {"text"}
            and isinstance(text, str)
            and len(text) <= 100000
        ):
            return text
    elif set(message) == {"elements"} and isinstance(message["elements"], list):
        return board.merge(saved, message["elements"])
    raise ValueError


@router.websocket("/live/{role}/{sid}/{part}/{index}")
async def live(
    ws: WebSocket,
    role: Literal["candidate", "staff"],
    sid: uuid.UUID,
    part: str,
    index: int,
    db: policy.Db,
) -> None:
    guest = role == "candidate"
    previous: Content | None = None
    writable = False

    def sync(raw: str | None) -> tuple[Content, bool]:
        # Lock the interview before looking up the room. Part changes, submit
        # and revocation use the same lock. Never hold it across socket I/O.
        try:
            item, edit = policy.live_access(ws, db, now(), sid, part, guest)
            section = section_of(snapshot(item), part)
            room = db.get(LiveRoom, (sid, part, index))
            if room is None:
                room = LiveRoom(
                    session_id=sid,
                    section_id=part,
                    material_index=index,
                    content=initial(section, index),
                )
                db.add(room)
            if raw is not None:
                if not edit:
                    raise FrozenRoom
                content = update(raw, room.content, guest, section, index)
                encoded = json.dumps(content, ensure_ascii=False).encode()
                if b"\\u0000" in encoded:
                    raise ValueError
                room.content = content
            result = room.content
            db.commit()
            return result, edit
        finally:
            db.rollback()

    await ws.accept()
    raw = None
    try:
        while True:
            try:
                value, edit = await run_in_threadpool(sync, raw)
            except FrozenRoom:
                await ws.send_json({"error": "Read only. Last save restored."})
                previous = None
                raw = None
                continue
            except (ValueError, RecursionError):
                await ws.send_json(
                    {"error": "Invalid or oversized edit. Last save restored."}
                )
                if raw is None:
                    await ws.close(4400)
                    return
                previous = None
                raw = None
                continue
            if previous != value or writable != edit or raw is not None:
                data: dict[str, Any] = {"editable": edit, "ack": raw is not None}
                if isinstance(value, str):
                    data["text"] = value
                else:
                    data["type"] = "scene" if previous is None else "update"
                    known = (
                        {e["id"]: e for e in previous}
                        if isinstance(previous, list)
                        else {}
                    )
                    changed: set[str] = (
                        {e["id"] for e in json.loads(raw)["elements"]} if raw else set()
                    )
                    data["elements"] = [
                        e
                        for e in value
                        if e["id"] in changed or known.get(e["id"]) != e
                    ]
                await ws.send_json(data)
                previous, writable = value, edit
            # Bound idle authorization checks and pick up peer commits even
            # if this browser never sends another message.
            raw = None
            try:
                packet = await asyncio.wait_for(ws.receive(), timeout=0.4)
            except TimeoutError:
                continue
            if packet["type"] == "websocket.disconnect":
                return
            raw = packet.get("text", "")
    except HTTPException as error:
        await ws.close(4401 if error.status_code == 401 else 4403)
    except WebSocketDisconnect:
        return

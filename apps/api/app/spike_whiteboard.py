"""Throwaway whiteboard relay spike: one in-memory room, no auth."""

from typing import Any

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

router = APIRouter()

# Latest version of each element, by id. Lost on restart.
scene: dict[str, dict[str, Any]] = {}
clients: set[WebSocket] = set()


def merge(elements: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Keep the newer version of each element and return the ones that changed."""
    changed = []
    for element in elements:
        current = scene.get(element["id"])
        # Same rule as Excalidraw's reconcile: higher version wins, and at an
        # equal version the lower versionNonce wins.
        if current is None or (element["version"], -element["versionNonce"]) > (
            current["version"],
            -current["versionNonce"],
        ):
            scene[element["id"]] = element
            changed.append(element)
    return changed


@router.websocket("/spike/board")
async def board(websocket: WebSocket) -> None:
    await websocket.accept()
    clients.add(websocket)
    await websocket.send_json({"type": "scene", "elements": list(scene.values())})
    try:
        while True:
            message = await websocket.receive_json()
            changed = merge(message["elements"])
            if not changed:
                continue
            for client in clients - {websocket}:
                await client.send_json({"type": "update", "elements": changed})
    except WebSocketDisconnect:
        clients.discard(websocket)

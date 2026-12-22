"""Validate Excalidraw data before merging or sharing it."""

import json
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field

Number = Annotated[float, Field(ge=-10_000_000, le=10_000_000)]
Point = Annotated[list[Number], Field(min_length=2, max_length=2)]
Identifier = Annotated[str, Field(pattern=r"\S", max_length=256)]
Color = Annotated[
    str, Field(pattern=r"^(#[0-9a-fA-F]{3,8}|[a-zA-Z]+|rgba?\([0-9., %]+\))$")
]
Element = dict[str, Any]


class Strict(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", allow_inf_nan=False)


class Binding(Strict):
    elementId: Identifier
    focus: Number
    gap: Number
    fixedPoint: Point | None = None


class Bound(Strict):
    id: Identifier
    type: Literal["arrow", "text"]


class Roundness(Strict):
    type: int = Field(ge=0, le=2**31 - 1)
    value: Number | None = None


class Segment(Strict):
    start: Point
    end: Point
    index: int = Field(ge=0, le=2**31 - 1)


class Drawing(Strict):
    id: Identifier
    type: Literal[
        "rectangle", "ellipse", "diamond", "text", "line", "arrow", "freedraw", "frame"
    ]
    version: int = Field(ge=1, le=2**53 - 1)
    versionNonce: int = Field(ge=0, le=2**32 - 1)
    isDeleted: bool
    x: Number
    y: Number
    width: Number
    height: Number
    angle: Number = 0
    seed: int = Field(default=0, ge=-(2**31), le=2**32 - 1)
    index: Annotated[str, Field(pattern="^[a-zA-Z0-9]+$", max_length=256)] | None = None
    strokeColor: Color = "black"
    backgroundColor: Color = "transparent"
    fillStyle: Literal["solid", "hachure", "cross-hatch", "zigzag"] = "solid"
    strokeWidth: Number = 1
    strokeStyle: Literal["solid", "dashed", "dotted"] = "solid"
    roughness: Number = 0
    opacity: Number = 100
    roundness: Roundness | None = None
    groupIds: list[Identifier] = []
    frameId: Identifier | None = None
    boundElements: list[Bound] | None = None
    updated: int = Field(default=0, ge=0, le=2**53 - 1)
    link: None = None
    locked: bool = False
    text: str = ""
    originalText: str = ""
    fontSize: float = Field(default=20, gt=0, le=10000)
    fontFamily: int = Field(default=1, ge=1, le=2**31 - 1)
    textAlign: Literal["left", "right", "center"] = "left"
    verticalAlign: Literal["top", "middle", "bottom"] = "top"
    containerId: Identifier | None = None
    autoResize: bool = True
    lineHeight: float = Field(default=1.25, gt=0, le=100)
    points: list[Point] = []
    lastCommittedPoint: Point | None = None
    startBinding: Binding | None = None
    endBinding: Binding | None = None
    startArrowhead: Identifier | None = None
    endArrowhead: Identifier | None = None
    elbowed: bool = False
    fixedSegments: list[Segment] | None = None
    startIsSpecial: bool | None = None
    endIsSpecial: bool | None = None
    pressures: list[Number] = []
    simulatePressure: bool = True
    name: str | None = None


def starting_scene(elements: list[Element]) -> list[Element]:
    defaults = dict(
        version=1, versionNonce=0, isDeleted=False, x=0, y=0, width=100, height=100
    )
    return merge([], [defaults | e for e in elements])


def validate(changes: list[object]) -> list[Element]:
    """Check a batch of incoming elements, all or nothing.

    Args:
        changes: Elements as sent by a client.

    Returns:
        The elements with only the fields that were sent.

    Raises:
        ValueError: If any element is invalid or an id repeats.
    """
    seen: set[str] = set()
    result = []
    for raw in changes:
        e = Drawing.model_validate(raw)
        if e.id in seen or (e.type in ("line", "arrow", "freedraw") and not e.points):
            raise ValueError("Invalid element")
        seen.add(e.id)
        result.append(e.model_dump(exclude_unset=True))
    return result


def newer(new: Element, old: Element | None) -> bool:
    """Apply the version rule: higher version, then lower nonce, else keep old."""
    return old is None or (new["version"], -new["versionNonce"]) > (
        old["version"],
        -old["versionNonce"],
    )


def check_size(count: int, size: int) -> None:
    """Refuse scenes over 5,000 elements or 4 MiB of UTF-8 JSON.

    Raises:
        ValueError: If the scene is too large.
    """
    if count > 5000 or size > 4 * 1024**2:
        raise ValueError("Scene too large")


def merge(saved: list[Element], changes: list[object]) -> list[Element]:
    scene = {e["id"]: e for e in saved}
    for e in validate(changes):
        if newer(e, scene.get(e["id"])):
            scene[e["id"]] = e
    result = list(scene.values())
    check_size(len(result), len(json.dumps(result, ensure_ascii=False).encode()))
    return result

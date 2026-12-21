from typing import Any

import pytest

from app.board import merge


def shape(**changes: Any) -> dict[str, Any]:
    return (
        dict(
            id="a",
            type="rectangle",
            version=2,
            versionNonce=4,
            x=1,
            y=2,
            width=5,
            height=7,
            isDeleted=False,
        )
        | changes
    )


@pytest.mark.parametrize(
    "changes",
    [
        {"version": 1},
        {"versionNonce": 5},
        {"x": 20},
    ],
)
def test_stale_or_tied_edit_cannot_restore_deleted_shape(
    changes: dict[str, int],
) -> None:
    saved = [shape(isDeleted=True)]
    assert merge(saved, [shape(**changes)]) == saved


def test_higher_version_then_lower_nonce_wins() -> None:
    assert merge([shape()], [shape(version=3)]) == [shape(version=3)]
    assert merge([shape()], [shape(versionNonce=1)]) == [shape(versionNonce=1)]


@pytest.mark.parametrize(
    "bad",
    [
        None,
        {},
        shape(id=" "),
        shape(type="image"),
        shape(link="https://example.org"),
        shape(version=True),
        shape(versionNonce="1"),
        shape(x=float("inf")),
        shape(isDeleted=1),
        shape(points=[[2]]),
        shape(boundElements=[{}]),
        shape(unknown=True),
        shape(width=None),
        shape(id="b"),
    ],
)
def test_bad_batch_is_atomic(bad: object) -> None:
    saved = [shape()]
    with pytest.raises(ValueError):
        merge(saved, [shape(id="b"), bad])
    assert saved == [shape()]


def test_scene_limits_apply_across_batches() -> None:
    saved = [shape(id=str(i)) for i in range(5000)]
    with pytest.raises(ValueError):
        merge(saved, [shape()])
    with pytest.raises(ValueError):
        merge([], [shape(type="text", text="x" * 4_194_304)])


@pytest.mark.parametrize(
    "fields",
    [
        {"seed": 2**80},
        {"updated": 2**80},
        {"fontFamily": 2**80},
        {"roundness": {"type": 2**80}},
        {"fixedSegments": [{"index": 2**80, "start": [0, 0], "end": [1, 1]}]},
    ],
)
def test_board_integers_are_bounded(fields: dict[str, Any]) -> None:
    with pytest.raises(ValueError):
        merge([], [shape(**fields)])

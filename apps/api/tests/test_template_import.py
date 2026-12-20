"""Tests for importing template files into the templates table.

These follow spec 01, "Where templates live". Every file here is built from
the fictional seed library template, so no real template content is used.
"""

import copy
import json
import os
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.db import Base
from app.tables import TemplateRecord
from app.template import Template
from app.template_import import import_templates

API_DIR = Path(__file__).resolve().parents[1]
SEED_PATH = API_DIR.parent.parent / "templates" / "demo-seed-library.json"

# Put in template content to check it never shows up in output.
MARKER = "SECRET-MARKER-7f3a"


@pytest.fixture
def session() -> Iterator[Session]:
    """Opens a session on the test database that is rolled back afterwards.

    Yields:
        A session whose commits only reach a savepoint, so nothing persists.
    """
    engine = create_engine(os.environ["DATABASE_URL"])
    connection = engine.connect()
    outer = connection.begin()
    Base.metadata.create_all(connection)
    db = Session(bind=connection, join_transaction_mode="create_savepoint")
    try:
        yield db
    finally:
        db.close()
        outer.rollback()
        connection.close()
        engine.dispose()


def seed(template_id: str = "demo-seed-library", version: int = 1) -> dict[str, Any]:
    """Returns the seed library template with a chosen id and version.

    Args:
        template_id: The id to give the template.
        version: The version to give the template.

    Returns:
        The template as a JSON-ready dict.
    """
    data: dict[str, Any] = json.loads(SEED_PATH.read_text())
    data["id"] = template_id
    data["version"] = version
    return data


def invalid_with_marker() -> dict[str, Any]:
    """Returns a template that fails validation and holds MARKER in its content.

    Returns:
        A template whose first section is one minute short, with MARKER in a
        prompt, a hint, an anchor and a material URL.
    """
    data = copy.deepcopy(seed("leaky"))
    section = data["sections"][0]
    section["minutes"]["75"] -= 1
    section["prompt"] = f"Prompt {MARKER}"
    section["hints"] = [f"Hint {MARKER}"]
    section["materials"] = [
        {
            "kind": "link",
            "label": "Doc",
            "url": f"https://example.com/{MARKER}",
            "audience": "interviewer",
        }
    ]
    data["criteria"][0]["anchors"]["1"] = f"Anchor {MARKER}"
    return data


def write(folder: Path, name: str, data: dict[str, Any] | str) -> Path:
    """Writes a template file into the folder.

    Args:
        folder: Where to write it.
        name: The file name.
        data: A template dict, or raw text for a broken file.

    Returns:
        The path written.
    """
    path = folder / name
    path.write_text(data if isinstance(data, str) else json.dumps(data))
    return path


def rows(session: Session) -> dict[tuple[str, int], dict[str, Any]]:
    """Reads every row of the templates table.

    Args:
        session: The test session.

    Returns:
        Each row's content, keyed by (id, version).
    """
    records = session.scalars(select(TemplateRecord)).all()
    return {(r.id, r.version): r.content for r in records}


def flagged_files(report: Any) -> set[str]:
    """Returns the names of the files a report flagged.

    Args:
        report: The import report.

    Returns:
        The flagged file names.
    """
    return {flag.file for flag in report.flagged}


def test_a_valid_file_imports(session: Session, tmp_path: Path) -> None:
    write(tmp_path, "a.json", seed("alpha"))

    report = import_templates(tmp_path, session)

    assert report.imported == [("alpha", 1)]
    assert report.flagged == []
    stored = rows(session)
    assert list(stored) == [("alpha", 1)]
    assert Template.model_validate(stored[("alpha", 1)]) == Template.model_validate(
        seed("alpha")
    )


def test_several_valid_files_import(session: Session, tmp_path: Path) -> None:
    write(tmp_path, "a.json", seed("alpha"))
    write(tmp_path, "b.json", seed("beta"))

    import_templates(tmp_path, session)

    assert set(rows(session)) == {("alpha", 1), ("beta", 1)}


def test_a_new_version_imports_next_to_the_old_one(
    session: Session, tmp_path: Path
) -> None:
    first = tmp_path / "first"
    second = tmp_path / "second"
    first.mkdir()
    second.mkdir()
    write(first, "v1.json", seed("alpha", 1))
    import_templates(first, session)
    original = rows(session)[("alpha", 1)]

    v2 = seed("alpha", 2)
    v2["name"] = "Version two"
    write(second, "v2.json", v2)
    report = import_templates(second, session)

    assert report.imported == [("alpha", 2)]
    stored = rows(session)
    assert set(stored) == {("alpha", 1), ("alpha", 2)}
    assert stored[("alpha", 1)] == original


def test_an_invalid_file_is_flagged_and_the_valid_ones_still_import(
    session: Session, tmp_path: Path
) -> None:
    write(tmp_path, "good.json", seed("alpha"))
    write(tmp_path, "bad.json", invalid_with_marker())

    report = import_templates(tmp_path, session)

    assert report.imported == [("alpha", 1)]
    assert flagged_files(report) == {"bad.json"}
    assert set(rows(session)) == {("alpha", 1)}


def test_a_flag_gives_a_reason_naming_what_is_wrong(
    session: Session, tmp_path: Path
) -> None:
    write(tmp_path, "bad.json", invalid_with_marker())

    report = import_templates(tmp_path, session)

    (flag,) = report.flagged
    assert flag.file == "bad.json"
    assert "minutes" in flag.reason


def test_a_flag_never_prints_template_content(
    session: Session,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
) -> None:
    write(tmp_path, "bad.json", invalid_with_marker())

    report = import_templates(tmp_path, session)

    out = capsys.readouterr()
    assert MARKER not in report.flagged[0].reason
    assert MARKER not in out.out + out.err
    assert MARKER not in caplog.text


def test_a_flag_never_prints_an_interviewer_note_or_starting_scene(
    session: Session,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
) -> None:
    data = seed("leaky-scene")
    first = data["sections"][0]
    first["interviewer_note"] = [f"Note {MARKER}"]
    first["starting_scene"] = [{"id": "label", "text": MARKER}]
    write(tmp_path, "bad.json", data)

    report = import_templates(tmp_path, session)

    out = capsys.readouterr()
    (flag,) = report.flagged
    assert "interviewer_note" in flag.reason
    assert MARKER not in flag.reason
    assert MARKER not in out.out + out.err
    assert MARKER not in caplog.text


def test_a_file_that_is_not_json_is_flagged_without_its_content(
    session: Session, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    write(tmp_path, "good.json", seed("alpha"))
    write(tmp_path, "broken.json", '{"id": "x", "prompt": "' + MARKER)

    report = import_templates(tmp_path, session)

    out = capsys.readouterr()
    assert flagged_files(report) == {"broken.json"}
    assert MARKER not in report.flagged[0].reason
    assert MARKER not in out.out + out.err
    assert set(rows(session)) == {("alpha", 1)}


def test_an_id_and_version_already_in_the_table_is_flagged_and_unchanged(
    session: Session, tmp_path: Path
) -> None:
    first = tmp_path / "first"
    second = tmp_path / "second"
    first.mkdir()
    second.mkdir()
    write(first, "v1.json", seed("alpha", 1))
    import_templates(first, session)
    original = rows(session)[("alpha", 1)]

    changed = seed("alpha", 1)
    changed["name"] = "Changed without a version bump"
    write(second, "again.json", changed)
    report = import_templates(second, session)

    assert report.imported == []
    (flag,) = report.flagged
    assert flag.file == "again.json"
    assert "alpha" in flag.reason and "1" in flag.reason
    assert rows(session) == {("alpha", 1): original}


def test_two_files_with_the_same_id_and_version_are_both_flagged(
    session: Session, tmp_path: Path
) -> None:
    write(tmp_path, "one.json", seed("alpha", 1))
    write(tmp_path, "two.json", seed("alpha", 1))
    write(tmp_path, "other.json", seed("beta", 1))

    report = import_templates(tmp_path, session)

    assert report.imported == [("beta", 1)]
    assert flagged_files(report) == {"one.json", "two.json"}
    assert set(rows(session)) == {("beta", 1)}


def run_command(*args: str) -> subprocess.CompletedProcess[str]:
    """Runs the import command the way a person would.

    Args:
        *args: Arguments after the module name.

    Returns:
        The finished process, with text output.
    """
    return subprocess.run(
        [sys.executable, "-m", "app.template_import", *args],
        cwd=API_DIR,
        env=os.environ.copy(),
        capture_output=True,
        text=True,
        check=False,
    )


def test_the_command_exits_1_and_names_a_flagged_file(tmp_path: Path) -> None:
    write(tmp_path, "bad.json", invalid_with_marker())

    result = run_command(str(tmp_path))

    assert result.returncode == 1
    assert "bad.json" in result.stdout + result.stderr
    assert MARKER not in result.stdout + result.stderr


def test_the_command_exits_0_on_an_empty_folder(tmp_path: Path) -> None:
    result = run_command(str(tmp_path))

    assert result.returncode == 0


def test_the_command_exits_2_when_the_folder_is_missing(tmp_path: Path) -> None:
    result = run_command(str(tmp_path / "missing"))

    assert result.returncode == 2

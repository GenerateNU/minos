"""Import template files into the templates table.

See spec 01, "Where templates live". Each file is handled on its own: valid
files are imported, and a bad or duplicate file is skipped and flagged. Flags
name the file and the problem but never print template content.

Run it with:
    uv run --env-file .env python -m app.template_import [folder]
"""

import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from pydantic import ValidationError
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.db import database_url
from app.tables import TemplateRecord
from app.template import Template

DEFAULT_FOLDER = Path(__file__).resolve().parents[3] / "templates" / "private"


@dataclass
class Flag:
    """A file that was skipped, and why."""

    file: str
    reason: str


@dataclass
class ImportReport:
    """What one import run did."""

    imported: list[tuple[str, int]] = field(default_factory=list)
    flagged: list[Flag] = field(default_factory=list)


def describe(error: ValidationError) -> str:
    """Says what is wrong with a file without quoting its content.

    Whole-template problems name only ids, numbers and format names, so their
    message is kept. Field problems give the location and Pydantic's message,
    except value errors, whose message can quote a material label.

    Args:
        error: The validation error for one file.

    Returns:
        One line per problem.
    """
    lines = []
    for problem in error.errors(include_input=False, include_url=False):
        where = ".".join(str(part) for part in problem["loc"])
        if problem["type"] == "json_invalid":
            lines.append("not valid JSON")
        elif not where:
            lines.append(problem["msg"].removeprefix("Value error, "))
        elif problem["type"] == "value_error":
            lines.append(f"{where}: invalid value")
        else:
            lines.append(f"{where}: {problem['msg']}")
    return "; ".join(lines)


def import_templates(folder: Path, session: Session) -> ImportReport:
    """Validates every JSON file in a folder and imports the valid ones.

    Args:
        folder: The folder to read *.json files from.
        session: The database session to write to. It is committed.

    Returns:
        The imported (id, version) pairs and the flagged files, in file name
        order.
    """
    report = ImportReport()
    valid: list[tuple[str, Template]] = []
    for path in sorted(folder.glob("*.json")):
        try:
            valid.append((path.name, Template.model_validate_json(path.read_bytes())))
        except ValidationError as error:
            report.flagged.append(Flag(path.name, describe(error)))

    counts = Counter((t.id, t.version) for _, t in valid)
    for name, template in valid:
        key = (template.id, template.version)
        label = f"id {template.id} version {template.version}"
        if counts[key] > 1:
            report.flagged.append(Flag(name, f"{label} appears in more than one file"))
        elif session.get(TemplateRecord, key) is not None:
            report.flagged.append(Flag(name, f"{label} is already imported"))
        else:
            session.add(
                TemplateRecord(
                    id=template.id,
                    version=template.version,
                    content=template.model_dump(mode="json"),
                )
            )
            report.imported.append(key)
    session.commit()
    return report


def main(args: list[str]) -> int:
    """Runs the import from the command line.

    Args:
        args: An optional folder path. Defaults to templates/private/.

    Returns:
        0 when nothing was flagged, 1 when a file was flagged, 2 when the
        folder does not exist.
    """
    folder = Path(args[0]) if args else DEFAULT_FOLDER
    if not folder.is_dir():
        print(f"Folder not found: {folder}", file=sys.stderr)
        return 2

    engine = create_engine(database_url(), hide_parameters=True)
    try:
        with Session(engine) as session:
            report = import_templates(folder, session)
    finally:
        engine.dispose()

    for template_id, version in report.imported:
        print(f"Imported {template_id} version {version}")
    for flag in report.flagged:
        print(f"Skipped {flag.file}: {flag.reason}", file=sys.stderr)
    if not report.imported and not report.flagged:
        print(f"Nothing to import in {folder}")
    return 1 if report.flagged else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

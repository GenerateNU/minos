"""Back up the Minos database by hand, or restore a backup.

Run from the repo root. The source database URL comes from DATABASE_URL, as
in docs/ops/deploy.md, and the restore target from RESTORE_DATABASE_URL.
Neither is ever printed: pg_dump and pg_restore run in the postgres:18-alpine
image from docker-compose.yml and receive the URL only through the
environment.

    uv run --project apps/api python ops/backup.py backup --out D:/minos-backups
    uv run --project apps/api python ops/backup.py restore D:/minos-backups/FILE.dump

A backup is written as FILE.dump.partial, checked, and only then renamed. The
check reads every table's rows back out of the file and compares the counts
with the source, read in the same snapshot as the dump. A manifest next to
the file records those counts, the schema revision and a SHA-256, never any
content. Exit code 0 means it worked; anything else prints FAILED and why.
"""

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlsplit

import psycopg

REPO = Path(__file__).resolve().parents[1]
IMAGE = "postgres:18-alpine"
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


class Failed(Exception):
    """A step failed. The message must never contain a connection string."""


def libpq(url: str) -> str:
    """Turn the app's SQLAlchemy URL into one libpq accepts."""
    return re.sub(r"^postgresql\+psycopg://", "postgresql://", url)


def redact(text: str, url: str) -> str:
    """Remove the URL and its password from tool output before showing it."""
    if not url:
        return text
    password = unquote(urlsplit(url).password or "")
    for secret in (url, libpq(url), container_url(url), password):
        if secret:
            text = text.replace(secret, "<hidden>")
    return text


def first_line(error: Exception, url: str) -> str:
    """The driver's message, without the URL or password."""
    lines = redact(str(error), url).strip().splitlines()
    return lines[0] if lines else type(error).__name__


def docker_args(url: str) -> list[str]:
    """Run the Postgres tools so they can reach the database.

    A local database is on the Docker host, which containers reach through
    host.docker.internal. The URL goes in the environment, not the arguments.
    """
    args = ["docker", "run", "--rm", "-i", "-e", "PGURL"]
    host = urlsplit(url).hostname
    if host in LOCAL_HOSTS:
        args += ["--add-host", "host.docker.internal:host-gateway"]
    return args


def container_url(url: str) -> str:
    parts = urlsplit(libpq(url))
    if parts.hostname in LOCAL_HOSTS:
        netloc = parts.netloc.replace(parts.hostname, "host.docker.internal", 1)
        parts = parts._replace(netloc=netloc.replace("[::1]", "host.docker.internal"))
    return parts.geturl()


def scalar(connection: psycopg.Connection, sql: str) -> Any:
    row = connection.execute(sql).fetchone()
    if row is None:
        raise Failed(f"no result from: {sql}")
    return row[0]


def tables(connection: psycopg.Connection) -> list[str]:
    return [
        row[0]
        for row in connection.execute(
            "SELECT table_name FROM information_schema.tables"
            " WHERE table_schema = 'public' AND table_type = 'BASE TABLE'"
            " ORDER BY table_name"
        )
    ]


def count_rows(connection: psycopg.Connection, names: list[str]) -> dict[str, int]:
    return {
        name: scalar(connection, f'SELECT count(*) FROM public."{name}"')
        for name in names
    }


def rows_in_dump(path: Path, url: str) -> dict[str, int]:
    """Count the rows of each table by reading the dump back as SQL.

    In COPY text format every row is one line, so counting the lines of each
    COPY block gives the row count without loading the data anywhere.
    """
    counts: dict[str, int] = {}
    current = None
    with path.open("rb") as dump:
        tool = subprocess.Popen(
            ["docker", "run", "--rm", "-i", IMAGE, "pg_restore", "--file=-"],
            stdin=dump,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        assert tool.stdout is not None
        for raw in tool.stdout:
            if current is None:
                match = re.match(rb'COPY public\.("?)([\w]+)\1 \(.*\) FROM stdin;', raw)
                if match:
                    current = match.group(2).decode()
                    counts[current] = 0
            elif raw.rstrip(b"\r\n") == b"\\.":
                current = None
            else:
                counts[current] += 1
        error = tool.stderr.read().decode(errors="replace") if tool.stderr else ""
        if tool.wait():
            raise Failed(
                f"the dump could not be read back: {redact(error, url).strip()}"
            )
    return counts


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for block in iter(lambda: file.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def backup(out: Path) -> Path:
    """Dump the database to a dated file in out, check it and write a manifest.

    Returns:
        The path of the finished backup.

    Raises:
        Failed: If anything went wrong. No partial file is left behind.
    """
    url = os.environ.get("DATABASE_URL", "")
    if not url:
        raise Failed("DATABASE_URL is not set")
    out = out.resolve()
    if out.is_relative_to(REPO):
        raise Failed(
            f"{out} is inside the repo. Backups hold candidate data, "
            "so keep them outside it."
        )
    out.mkdir(parents=True, exist_ok=True)
    database = urlsplit(url).path.lstrip("/") or "database"
    stamp = datetime.now(UTC).strftime("%Y-%m-%dT%H%M%SZ")
    final = out / f"{database}-{stamp}.dump"
    partial = final.with_name(final.name + ".partial")

    try:
        with psycopg.connect(libpq(url)) as connection:
            connection.isolation_level = psycopg.IsolationLevel.REPEATABLE_READ
            connection.read_only = True
            snapshot = scalar(connection, "SELECT pg_export_snapshot()")
            names = tables(connection)
            if "alembic_version" not in names:
                raise Failed(
                    "the database has no alembic_version table, "
                    "so it is not a Minos database"
                )
            expected = count_rows(connection, names)
            revision = scalar(connection, "SELECT version_num FROM alembic_version")
            # The dump reads the same snapshot while this transaction stays open.
            with partial.open("wb") as file:
                dump = subprocess.run(
                    [
                        *docker_args(url),
                        "-e",
                        "SNAPSHOT",
                        IMAGE,
                        "sh",
                        "-c",
                        "exec pg_dump --format=custom --no-owner --no-acl"
                        ' --snapshot="$SNAPSHOT" --dbname="$PGURL"',
                    ],
                    env={
                        **os.environ,
                        "PGURL": container_url(url),
                        "SNAPSHOT": snapshot,
                    },
                    stdout=file,
                    stderr=subprocess.PIPE,
                )
            if dump.returncode:
                error = redact(dump.stderr.decode(errors="replace"), url)
                raise Failed(f"pg_dump exited {dump.returncode}: {error.strip()}")
            connection.rollback()
    except psycopg.Error as error:
        partial.unlink(missing_ok=True)
        raise Failed(f"could not read the database: {first_line(error, url)}") from None
    except BaseException:
        partial.unlink(missing_ok=True)
        raise

    try:
        found = rows_in_dump(partial, url)
        missing = sorted(set(expected) - set(found))
        if missing:
            raise Failed(f"tables missing from the dump: {', '.join(missing)}")
        wrong = [
            f"{t} ({found[t]} of {n})" for t, n in expected.items() if found[t] != n
        ]
        if wrong:
            raise Failed(f"row counts differ from the database: {', '.join(wrong)}")
        manifest = {
            "database": database,
            "taken_at": stamp,
            "schema_revision": revision,
            "rows": expected,
            "bytes": partial.stat().st_size,
            "sha256": sha256(partial),
        }
        final.with_suffix(".json").write_text(json.dumps(manifest, indent=2) + "\n")
        partial.replace(final)
    except BaseException:
        partial.unlink(missing_ok=True)
        final.with_suffix(".json").unlink(missing_ok=True)
        raise
    total = sum(expected.values())
    print(f"BACKUP OK: {final}")
    print(
        f"  {len(expected)} tables, {total} rows, all matched;"
        f" {manifest['bytes']} bytes; revision {revision}"
    )
    return final


def restore(path: Path) -> None:
    """Restore a checked backup into the empty database at RESTORE_DATABASE_URL.

    Raises:
        Failed: If the file does not match its manifest, the target is not
            empty, pg_restore fails or the restored row counts differ.
    """
    url = os.environ.get("RESTORE_DATABASE_URL", "")
    if not url:
        raise Failed("RESTORE_DATABASE_URL is not set")
    if url == os.environ.get("DATABASE_URL"):
        raise Failed("RESTORE_DATABASE_URL is the same as DATABASE_URL")
    manifest_path = path.with_suffix(".json")
    if not path.is_file() or not manifest_path.is_file():
        raise Failed(f"{path.name} or its manifest {manifest_path.name} is missing")
    manifest = json.loads(manifest_path.read_text())
    if sha256(path) != manifest["sha256"]:
        raise Failed("the file does not match its manifest's SHA-256")
    try:
        with psycopg.connect(libpq(url)) as connection:
            if tables(connection):
                raise Failed(
                    "the target database is not empty. "
                    "Restore only into a new database."
                )
        with path.open("rb") as file:
            result = subprocess.run(
                [
                    *docker_args(url),
                    IMAGE,
                    "sh",
                    "-c",
                    "exec pg_restore --no-owner --no-acl --exit-on-error"
                    ' --single-transaction --dbname="$PGURL"',
                ],
                env={**os.environ, "PGURL": container_url(url)},
                stdin=file,
                stderr=subprocess.PIPE,
            )
        if result.returncode:
            error = redact(result.stderr.decode(errors="replace"), url)
            raise Failed(f"pg_restore exited {result.returncode}: {error.strip()}")
        with psycopg.connect(libpq(url)) as connection:
            restored = count_rows(connection, tables(connection))
            revision = scalar(connection, "SELECT version_num FROM alembic_version")
    except psycopg.Error as error:
        raise Failed(
            f"could not reach the target database: {first_line(error, url)}"
        ) from None
    wrong = [
        f"{t} ({restored.get(t, 'missing')} of {n})"
        for t, n in manifest["rows"].items()
        if restored.get(t) != n
    ]
    if wrong:
        raise Failed(f"restored row counts differ: {', '.join(wrong)}")
    if revision != manifest["schema_revision"]:
        raise Failed("the restored schema revision differs from the manifest")
    print(
        f"RESTORE OK: {sum(restored.values())} rows in {len(restored)} tables"
        f" match {manifest_path.name}"
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    steps = parser.add_subparsers(dest="step", required=True)
    steps.add_parser("backup").add_argument("--out", type=Path, required=True)
    steps.add_parser("restore").add_argument("file", type=Path)
    args = parser.parse_args()
    try:
        if args.step == "backup":
            backup(args.out)
        else:
            restore(args.file)
    except Failed as error:
        print(f"{args.step.upper()} FAILED: {error}", file=sys.stderr)
        return 1
    except Exception as error:
        message = f"{type(error).__name__}: {error}"
        for name in ("DATABASE_URL", "RESTORE_DATABASE_URL"):
            message = redact(message, os.environ.get(name, ""))
        print(f"{args.step.upper()} FAILED: {message}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

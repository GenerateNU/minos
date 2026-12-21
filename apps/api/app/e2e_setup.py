"""Reset the end-to-end test database: empty it, migrate, import public templates.

Playwright runs this before starting the API. It refuses any database that is
not on this machine or whose name doesn't end in `_e2e`, so it can never wipe
the dev database or Neon.

Run from apps/api with DATABASE_URL set: `uv run python -m app.e2e_setup`.
"""

import sys
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.db import database_url
from app.template_import import import_templates

API_DIR = Path(__file__).resolve().parents[1]
PUBLIC_TEMPLATES = API_DIR.parent.parent / "templates"
LOCAL_HOSTS = {"localhost", "127.0.0.1"}


def main() -> int:
    """Reset the database named in DATABASE_URL.

    Returns:
        0 when ready, 1 if a public template was flagged, 2 if the database is
        not a local `_e2e` one.
    """
    url = make_url(database_url())
    if url.host not in LOCAL_HOSTS or not (url.database or "").endswith("_e2e"):
        print("Refusing: DATABASE_URL must be a local database ending in _e2e.")
        return 2

    admin = create_engine(
        url.set(database="postgres"), isolation_level="AUTOCOMMIT", hide_parameters=True
    )
    with admin.connect() as connection:
        exists = connection.scalar(
            text("SELECT 1 FROM pg_database WHERE datname = :name"),
            {"name": url.database},
        )
        if not exists:
            connection.execute(text(f'CREATE DATABASE "{url.database}"'))
    admin.dispose()

    engine = create_engine(url, hide_parameters=True)
    with engine.begin() as connection:
        connection.execute(text("DROP SCHEMA public CASCADE"))
        connection.execute(text("CREATE SCHEMA public"))
    command.upgrade(Config(str(API_DIR / "alembic.ini")), "head")

    with Session(engine) as session:
        report = import_templates(PUBLIC_TEMPLATES, session)
    engine.dispose()
    for flag in report.flagged:
        print(f"Flagged {flag.file}: {flag.reason}")
    return 1 if report.flagged else 0


if __name__ == "__main__":
    sys.exit(main())

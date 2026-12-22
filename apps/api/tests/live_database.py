"""A dedicated database for the live tests, which commit and then empty it.

The live tests need real commits (see test_live). Emptying a database is only
allowed on a local server and a database named for tests, so the dev
database on the same Docker Postgres and Neon are never touched.
"""

from typing import Any

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL, make_url

from app.db import Base

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
NAME = "minos_live_test"


def check_disposable(url: URL) -> None:
    """Refuse any database that is not local and named for tests.

    Raises:
        pytest.UsageError: If the host is not local or the name lacks _test.
    """
    if url.host not in LOCAL_HOSTS or not (url.database or "").endswith("_test"):
        raise pytest.UsageError(
            f"Refusing to empty {url.database!r} on {url.host!r}. Live tests only "
            "empty a local database whose name ends in _test."
        )


def wipe(connection: Any) -> None:
    """Empty every app table, after checking the database is disposable."""
    check_disposable(connection.engine.url)
    names = ", ".join(t.name for t in Base.metadata.sorted_tables)
    connection.execute(text(f"TRUNCATE {names} CASCADE"))


def live_url(test_url: str) -> URL:
    """Create the live test database next to the test database if needed.

    Args:
        test_url: The test database URL, which stays untouched.

    Returns:
        The URL of the dedicated live test database, with its tables.
    """
    url = make_url(test_url).set(database=NAME)
    check_disposable(url)
    server = create_engine(make_url(test_url), isolation_level="AUTOCOMMIT")
    with server.connect() as connection:
        found = connection.scalar(
            text("SELECT 1 FROM pg_database WHERE datname = :name"), {"name": NAME}
        )
        if not found:
            connection.execute(text(f"CREATE DATABASE {NAME}"))
    server.dispose()
    engine = create_engine(url)
    Base.metadata.create_all(engine)
    engine.dispose()
    return url

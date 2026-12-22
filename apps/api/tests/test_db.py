"""The API's database engine survives connections closed by the server.

Neon suspends an idle database and closes every connection. The next request
must not fail on a pooled connection that is already gone.
"""

import os
from collections.abc import Iterator

import pytest
from live_database import live_url
from sqlalchemy import create_engine, text

from app import db as app_db


@pytest.fixture
def app_engine(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    # A real pooled engine on the local live test database, like production.
    url = live_url(os.environ["DATABASE_URL"])
    monkeypatch.setenv("DATABASE_URL", url.render_as_string(hide_password=False))
    app_db.engine.cache_clear()
    yield
    app_db.engine().dispose()
    app_db.engine.cache_clear()


def test_a_request_after_the_server_closed_its_connection_succeeds(
    app_engine: None,
) -> None:
    session = next(app_db.get_db())
    pid = session.scalar(text("SELECT pg_backend_pid()"))
    session.close()

    admin = create_engine(live_url(os.environ["DATABASE_URL"]))
    with admin.connect() as connection:
        assert connection.scalar(
            text("SELECT pg_terminate_backend(:pid)"), {"pid": pid}
        )
    admin.dispose()

    session = next(app_db.get_db())
    assert session.scalar(text("SELECT 1")) == 1
    session.close()

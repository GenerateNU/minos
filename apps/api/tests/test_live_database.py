"""Guard for the live test database.

The live tests empty their database, so they must only ever touch a local,
dedicated test database, never the dev database or Neon.
"""

from typing import Any

import pytest
from live_database import check_disposable, wipe
from sqlalchemy.engine import make_url


@pytest.mark.parametrize(
    "url",
    [
        "postgresql+psycopg://u:p@ep-cool-1.us-east-2.aws.neon.tech/minos_test",
        "postgresql+psycopg://u:p@db.example.org:5432/minos_test",
        "postgresql+psycopg://minos:minos@localhost:5433/minos",
        "postgresql+psycopg://minos:minos@127.0.0.1:5433/minos_dev",
        "postgresql+psycopg://minos:minos@127.0.0.1:5433/test_minos",
        "postgresql+psycopg://minos:minos@127.0.0.1:5433/",
    ],
)
def test_the_guard_refuses_anything_but_a_local_test_database(url: str) -> None:
    with pytest.raises(pytest.UsageError):
        check_disposable(make_url(url))


@pytest.mark.parametrize("host", ["localhost", "127.0.0.1", "[::1]"])
def test_the_guard_allows_a_local_test_database(host: str) -> None:
    check_disposable(make_url(f"postgresql+psycopg://m:m@{host}:5433/minos_live_test"))


def test_nothing_is_deleted_when_the_guard_refuses() -> None:
    statements: list[Any] = []

    class Connection:
        class engine:  # noqa: N801 (mimics SQLAlchemy's attribute)
            url = make_url("postgresql+psycopg://minos:minos@localhost:5433/minos")

        def execute(self, statement: Any) -> None:
            statements.append(statement)

    with pytest.raises(pytest.UsageError):
        wipe(Connection())
    assert statements == []

import os
from collections.abc import Iterator
from functools import cache

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import DeclarativeBase, Session


class Base(DeclarativeBase):
    """Parent class for every table. Alembic reads Base.metadata."""


def database_url() -> str:
    """Read the database URL from the environment.

    Locally it points at Docker Postgres or the Neon dev branch (see
    .env.example). In deployment it is the Neon connection string with the
    scheme set to postgresql+psycopg://.

    Returns:
        The value of DATABASE_URL.

    Raises:
        RuntimeError: If DATABASE_URL is not set.
    """
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise RuntimeError(
            "DATABASE_URL is not set. Copy apps/api/.env.example to apps/api/.env "
            "and run commands with `uv run --env-file .env ...`."
        )
    return url


@cache
def engine() -> Engine:
    """Create the API's database engine once, on first use.

    Neon closes every connection when it suspends an idle database, so check
    a pooled connection before reusing it.

    Returns:
        An engine for DATABASE_URL.
    """
    return create_engine(database_url(), hide_parameters=True, pool_pre_ping=True)


def get_db() -> Iterator[Session]:
    """Give a request its own database session, closed afterwards.

    Yields:
        A session. Endpoints commit their own changes.
    """
    with Session(engine()) as session:
        yield session

from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine, pool

import app.tables  # noqa: F401  (registers tables on Base.metadata)
from app.db import Base, database_url

if context.config.config_file_name is not None:
    fileConfig(context.config.config_file_name)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """Print the SQL instead of running it (alembic upgrade --sql)."""
    context.configure(
        url=database_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    engine = create_engine(
        database_url(), poolclass=pool.NullPool, hide_parameters=True
    )
    with engine.connect() as connection:
        if context.config.attributes.get("startup"):
            # NullPool closes this direct session after the upgrade, releasing
            # the lock even on failure. End autobegin before Alembic takes over.
            connection.exec_driver_sql("SELECT pg_advisory_lock(731010)")
            connection.commit()
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()

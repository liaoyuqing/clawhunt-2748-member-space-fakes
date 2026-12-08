"""Alembic environment: the URL and optional schema both come from env vars."""

from __future__ import annotations

import os
from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine, pool, text

from e2e.fakes.models import Base

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

SCHEMA = os.environ.get("FAKES_DB_SCHEMA") or None
URL = os.environ.get("FAKES_DATABASE_URL")
if not URL:
    raise RuntimeError("FAKES_DATABASE_URL must be set to run migrations")

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    context.configure(
        url=URL,
        target_metadata=target_metadata,
        literal_binds=True,
        include_schemas=bool(SCHEMA),
        version_table_schema=SCHEMA,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    engine = create_engine(URL, poolclass=pool.NullPool)
    with engine.connect() as connection:
        if SCHEMA:
            connection.execute(text('CREATE SCHEMA IF NOT EXISTS "' + SCHEMA + '"'))
            connection.commit()
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            include_schemas=bool(SCHEMA),
            version_table_schema=SCHEMA,
            compare_type=True,
        )
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()

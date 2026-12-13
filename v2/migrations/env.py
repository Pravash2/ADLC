"""Alembic's entry point: connects to the database and compares it with our tables."""

import asyncio
from logging.config import fileConfig

from alembic import context
from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_engine_from_config

from adlc.core.settings import load_settings
from adlc.db.tables import Base

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata
# The address comes from v2/.env, never from alembic.ini. "%" must be doubled for configparser.
url = load_settings().database_url.get_secret_value()
config.set_main_option("sqlalchemy.url", url.replace("%", "%%"))

# Tables owned by LangGraph, created by its own setup() calls, not by us.
FOREIGN_TABLES = {"store", "store_migrations", "store_vectors", "vector_migrations"}


def include_object(
    obj: object, name: str | None, type_: str, reflected: bool, compare_to: object
) -> bool:
    """Ignore LangGraph's checkpoint and store tables.

    Without this, autogenerate sees them in the database but not in our tables,
    and proposes to DROP them.
    """
    if type_ == "table" and reflected and name is not None:
        return not (name.startswith("checkpoint") or name in FOREIGN_TABLES)
    return True


def run_migrations_offline() -> None:
    """Print the SQL instead of running it."""
    context.configure(
        url=config.get_main_option("sqlalchemy.url"),
        target_metadata=target_metadata,
        include_object=include_object,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        include_object=include_object,
    )
    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    connectable = async_engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)
    await connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    asyncio.run(run_async_migrations())

"""Where the graph saves its state: Postgres, so a run can wait at a gate for days.

LangGraph's saver talks to Postgres through psycopg, but our DATABASE_URL is written for
SQLAlchemy's asyncpg driver. psycopg_url() fixes the one word that differs.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from sqlalchemy.engine import make_url


def psycopg_url(database_url: str) -> str:
    """postgresql+asyncpg://u:p@host/db  ->  postgresql://u:p@host/db"""
    # TODO(pravash): return the same URL with the driver part removed ("+asyncpg" is the
    #   SQLAlchemy driver name; psycopg wants plain "postgresql").
    #   Careful: turning a URL back into text hides the password unless you ask not to.
    #   — hint: make_url(...).set(drivername="postgresql").render_as_string(hide_password=False)
    return make_url(database_url).set(drivername="postgresql").render_as_string(hide_password=False)


@asynccontextmanager
async def open_saver(database_url: str) -> AsyncIterator[AsyncPostgresSaver]:
    """Open a connection, make sure the checkpoint tables exist, hand out the saver,
    close the connection when the `async with` block ends."""
    # TODO(pravash): use AsyncPostgresSaver.from_conn_string(...) as an async context manager,
    #   call `await saver.setup()` once (it creates the tables, and is safe to repeat),
    #   then `yield saver`.
    #   — hint: async with AsyncPostgresSaver.from_conn_string(psycopg_url(database_url)) as saver:
    async with AsyncPostgresSaver.from_conn_string(psycopg_url(database_url)) as saver:
        await saver.setup()
        yield saver

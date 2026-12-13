"""Shared test setup: a real Postgres database called adlc_test, rebuilt for every test."""

import os
import socket
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass

import pytest
from sqlalchemy import NullPool
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from adlc.core.enums import Stage
from adlc.core.settings import Settings, load_settings
from adlc.db.tables import Agent, Base, Org, Run, User, WorkItem

# Tests never use the keys in your .env: a real token there once sent test runs towards real
# Jira and a real model. Only the database address is taken from it.
os.environ.setdefault("DATABASE_URL", load_settings().database_url.get_secret_value())
Settings.model_config["env_file"] = None
for _name in list(os.environ):
    if _name.startswith(
        ("JIRA_", "OPENAI_", "ANTHROPIC_", "LANGFUSE_", "SENTRY_", "GITHUB_", "ADLC_GITHUB_")
    ):
        del os.environ[_name]

LOCAL = {None, "", "localhost", "127.0.0.1", "::1", "0.0.0.0", "host.docker.internal"}
_resolve = socket.getaddrinfo


def _local_only(host: object, *args: object, **kwargs: object) -> object:
    name = host.decode() if isinstance(host, bytes) else host
    if name not in LOCAL:
        raise OSError(f"tests may not use the internet: {name}")
    return _resolve(host, *args, **kwargs)  # type: ignore[arg-type]


socket.getaddrinfo = _local_only  # type: ignore[assignment]


def test_database_url() -> str:
    """The same server as the app, but a database whose name must contain 'test'."""
    name = os.environ.get("ADLC_TEST_DB", "adlc_test")
    assert "test" in name, "refusing to wipe a database that is not a test database"
    url = make_url(load_settings().database_url.get_secret_value())
    return url.set(database=name).render_as_string(hide_password=False)


@dataclass
class Seed:
    """Ids of a small world: two organisations, and one work item and run in org A."""

    org_a: uuid.UUID
    org_b: uuid.UUID
    user_a: uuid.UUID
    work_item_a: uuid.UUID
    run_a: uuid.UUID


@pytest.fixture
async def session() -> AsyncIterator[AsyncSession]:
    engine = create_async_engine(test_database_url(), poolclass=NullPool)
    async with engine.begin() as conn:  # clean tables for every test
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    async with AsyncSession(engine, expire_on_commit=False) as s:
        yield s
    await engine.dispose()


@pytest.fixture
async def seed(session: AsyncSession) -> Seed:
    org_a, org_b = Org(name="A", slug="a"), Org(name="B", slug="b")
    session.add_all([org_a, org_b])
    await session.flush()
    user = User(org_id=org_a.id, email="u@a.test", name="U")
    agent = Agent(
        org_id=org_a.id, stage=Stage.fix, name="fix", version=1, model="m",
        system_prompt="p", max_steps=25, cost_limit_usd=1,
    )  # fmt: skip
    item = WorkItem(org_id=org_a.id, external_key="MOB-1", title="Crash", repo="mobile-app")
    session.add_all([user, agent, item])
    await session.flush()
    run = Run(
        org_id=org_a.id,
        work_item_id=item.id,
        agent_id=agent.id,
        stage=Stage.fix,
        model="m",
    )
    session.add(run)
    await session.flush()
    return Seed(org_a.id, org_b.id, user.id, item.id, run.id)

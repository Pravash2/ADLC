import uuid
from typing import Any

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from adlc.core.config import load_config
from adlc.db.effect_log import PostgresEffectLog
from adlc.db.recorder import PostgresRecorder
from adlc.fakes import FakeTracker
from adlc.graph.build import build_graph
from adlc.graph.checkpoint import open_saver
from adlc.graph.effects import once
from adlc.graph.state import Deps
from tests import conftest
from tests.conftest import Seed


def sessions_of(session: AsyncSession) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(session.bind, expire_on_commit=False)  # type: ignore[arg-type]


async def test_record_then_seen_and_recording_twice_is_fine(
    session: AsyncSession, seed: Seed
) -> None:
    await session.commit()
    log = PostgresEffectLog(sessions_of(session), seed.org_a)
    assert await log.seen("BUG-1:post_rca:comment:0") is False
    await log.record("BUG-1:post_rca:comment:0")
    assert await log.seen("BUG-1:post_rca:comment:0") is True
    await log.record("BUG-1:post_rca:comment:0")  # already there: no error


async def test_the_same_key_in_another_org_is_a_different_write(
    session: AsyncSession, seed: Seed
) -> None:
    await session.commit()
    a = PostgresEffectLog(sessions_of(session), seed.org_a)
    b = PostgresEffectLog(sessions_of(session), seed.org_b)
    await a.record("k")
    assert await b.seen("k") is False


async def test_a_real_restart_between_crash_and_resume_still_posts_one_comment(
    session: AsyncSession, seed: Seed
) -> None:
    await session.commit()
    url = conftest.test_database_url()
    tracker = FakeTracker(fail_label="adlc-rca-ready")  # the outside world: one ticket, outlives us
    ticket = {
        "key": f"BUG-{uuid.uuid4().hex[:8]}",
        "summary": "crash",
        "status": "Ready",
    }
    thread: Any = {"configurable": {"thread_id": ticket["key"]}}

    # process 1: posts the comment, then the label call fails, so the node is not saved
    async with open_saver(url) as saver:
        deps = Deps(
            config=load_config(),
            llms={},
            tracker=tracker,
            effects=PostgresEffectLog(sessions_of(session), seed.org_a),
            recorder=PostgresRecorder(sessions_of(session), seed.org_a),
        )
        app = build_graph(deps, saver)
        with pytest.raises(RuntimeError):
            await app.ainvoke({"ticket": ticket}, thread)
    assert len([c for c in tracker.comments if "root cause" in c[1]]) == 1

    # process 2: new connection, new graph, new done list object, same Postgres
    async with open_saver(url) as saver:
        deps = Deps(
            config=load_config(),
            llms={},
            tracker=tracker,
            effects=PostgresEffectLog(sessions_of(session), seed.org_a),
            recorder=PostgresRecorder(sessions_of(session), seed.org_a),
        )
        app = build_graph(deps, saver)
        await app.ainvoke(None, thread)
        assert (await app.aget_state(thread)).next == ("gate_rca",)
    assert len([c for c in tracker.comments if "root cause" in c[1]]) == 1
    assert (ticket["key"], "adlc-rca-ready") in tracker.labels


async def test_once_with_the_postgres_log_skips_a_repeat(session: AsyncSession, seed: Seed) -> None:
    await session.commit()
    log = PostgresEffectLog(sessions_of(session), seed.org_a)
    calls: list[int] = []

    async def do() -> None:
        calls.append(1)

    assert await once(log, "k", do) is True
    assert await once(log, "k", do) is False
    assert calls == [1]

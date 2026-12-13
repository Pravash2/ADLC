from collections.abc import AsyncIterator

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from adlc.db.lock import AlreadyRunning, runner_lock
from tests import conftest


@pytest.fixture
async def engine() -> AsyncIterator[AsyncEngine]:
    # a normal pool on purpose: a connection goes back to the pool still open, so only an
    # explicit unlock releases the lock
    engine = create_async_engine(conftest.test_database_url())
    yield engine
    await engine.dispose()


async def test_a_second_runner_is_refused(engine: AsyncEngine) -> None:
    async with runner_lock(engine):
        with pytest.raises(AlreadyRunning):
            async with runner_lock(engine):
                pass


async def test_the_lock_is_free_again_after_the_block(engine: AsyncEngine) -> None:
    async with runner_lock(engine):
        pass
    async with runner_lock(engine):  # would raise AlreadyRunning if the unlock was missed
        pass


async def test_the_lock_is_released_when_the_block_fails(engine: AsyncEngine) -> None:
    with pytest.raises(ValueError):
        async with runner_lock(engine):
            raise ValueError("runner crashed")
    async with runner_lock(engine):
        pass

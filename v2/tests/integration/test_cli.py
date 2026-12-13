import uuid

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from adlc.cli import run_cli
from adlc.db.intake_state import IntakeState
from adlc.db.repos import get_or_create_org
from tests import conftest


@pytest.fixture(autouse=True)
def use_test_database(monkeypatch: pytest.MonkeyPatch, session: object) -> None:
    monkeypatch.setenv("DATABASE_URL", conftest.test_database_url())


async def _intake_handles() -> tuple[async_sessionmaker[AsyncSession], uuid.UUID]:
    """A second look at the same database, to check what the CLI wrote."""
    sessions = async_sessionmaker(
        create_async_engine(conftest.test_database_url()), expire_on_commit=False
    )
    async with sessions() as session:
        org = await get_or_create_org(session, "local", "Local")
        await session.commit()
    return sessions, org.id


def new_key() -> str:
    return f"BUG-{uuid.uuid4().hex[:8]}"


async def test_run_approve_merge_work_as_separate_commands(
    capsys: pytest.CaptureFixture[str],
) -> None:
    key = new_key()
    assert await run_cli(["run", key, "--summary", "crash"]) == 0
    assert f"{key}: waiting at gate 'rca'" in capsys.readouterr().out

    assert await run_cli(["status", key]) == 0  # a new connection, same run
    assert "gate 'rca'" in capsys.readouterr().out

    assert await run_cli(["approve", key, "--by", "sam"]) == 0
    assert "gate 'merge'" in capsys.readouterr().out

    assert await run_cli(["merge", key]) == 0
    assert "outcome: merged" in capsys.readouterr().out


async def test_reject_ends_the_run(capsys: pytest.CaptureFixture[str]) -> None:
    key = new_key()
    await run_cli(["run", key, "--summary", "crash"])
    assert await run_cli(["reject", key, "--by", "sam", "--note", "wrong file"]) == 0
    assert "outcome: rejected" in capsys.readouterr().out


async def test_a_gate_1_answer_without_a_name_is_refused_and_the_run_keeps_waiting(
    capsys: pytest.CaptureFixture[str],
) -> None:
    key = new_key()
    await run_cli(["run", key, "--summary", "crash"])
    capsys.readouterr()
    for command in ("approve", "reject"):
        assert await run_cli([command, key]) == 1
        assert "say who you are" in capsys.readouterr().out
    assert await run_cli(["status", key]) == 0
    assert "gate 'rca'" in capsys.readouterr().out  # nothing was sent into the run


async def test_revise_needs_a_hint_then_waits_at_gate_1_again(
    capsys: pytest.CaptureFixture[str],
) -> None:
    key = new_key()
    await run_cli(["run", key, "--summary", "crash"])
    assert await run_cli(["revise", key, "--by", "sam"]) == 1
    assert "say what to look at" in capsys.readouterr().out
    assert await run_cli(["revise", key, "--by", "sam", "--note", "the cache"]) == 0
    assert f"{key}: waiting at gate 'rca'" in capsys.readouterr().out


async def test_wrong_gate_unknown_run_and_duplicate_run_are_refused(
    capsys: pytest.CaptureFixture[str],
) -> None:
    key = new_key()
    assert await run_cli(["approve", key]) == 1
    assert f"no run for {key}" in capsys.readouterr().out

    await run_cli(["run", key, "--summary", "crash"])
    assert await run_cli(["merge", key]) == 1  # waiting at rca, not merge
    assert "not waiting at gate 'merge'" in capsys.readouterr().out
    assert await run_cli(["run", key, "--summary", "again"]) == 1
    assert "already has a run" in capsys.readouterr().out


async def test_pause_and_unpause_flip_the_intake_switch(
    capsys: pytest.CaptureFixture[str],
) -> None:
    sessions, org_id = await _intake_handles()
    state = IntakeState(sessions, org_id)
    assert await state.paused() is False

    assert await run_cli(["pause", "--by", "sam"]) == 0
    assert "intake paused by sam" in capsys.readouterr().out
    assert await state.paused() is True

    assert await run_cli(["unpause"]) == 0
    assert "intake unpaused by cli" in capsys.readouterr().out
    assert await state.paused() is False

from pathlib import Path

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from adlc.adapters.tracker.file import FileTracker, scenario_tickets
from adlc.cli import run_cli
from adlc.core.config import load_config
from adlc.core.models import Ticket
from adlc.db.intake_state import IntakeState
from adlc.db.lock import runner_lock
from adlc.db.repos import get_or_create_org
from adlc.serve import serve
from tests import conftest

SCENARIO = Path(__file__).parents[2] / "fixtures/scenarios/coverage-keyerror/scenario.json"


@pytest.fixture(autouse=True)
def use_test_database(monkeypatch: pytest.MonkeyPatch, session: object) -> None:
    monkeypatch.setenv("DATABASE_URL", conftest.test_database_url())


def tracker_at(path: Path) -> FileTracker:
    cfg = load_config()
    return FileTracker(path, cfg.tracker.ready_status, cfg.labels.intake)


async def state_of_local_org() -> IntakeState:
    sessions = async_sessionmaker(
        create_async_engine(conftest.test_database_url()), expire_on_commit=False
    )
    async with sessions() as session:
        org = await get_or_create_org(session, "local", "Local")
        await session.commit()
    return IntakeState(sessions, org.id)


async def test_serve_claims_only_the_ready_ticket_and_parks_it_at_gate_1(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "tickets.json"
    tracker = tracker_at(path)
    tracker.seed(scenario_tickets(SCENARIO))  # 101 ready, 102 In Progress, 103 no label

    assert await serve(conftest.test_database_url(), path, interval=0, max_polls=1) == 0

    assert "SCRUM-101: waiting at rca" in capsys.readouterr().out
    assert (await tracker.get("SCRUM-101")).labels.count("adlc-picked") == 1
    assert "adlc-picked" not in (await tracker.get("SCRUM-102")).labels
    assert "adlc-picked" not in (await tracker.get("SCRUM-103")).labels
    assert await run_cli(["status", "SCRUM-101"]) == 0
    assert "gate 'rca'" in capsys.readouterr().out


async def test_a_claimed_ticket_is_not_claimed_twice(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "tickets.json"
    tracker_at(path).seed(scenario_tickets(SCENARIO))
    await serve(conftest.test_database_url(), path, interval=0, max_polls=3)
    assert capsys.readouterr().out.count("SCRUM-101: waiting at rca") == 1


async def test_parked_runs_do_not_block_a_third(tmp_path: Path) -> None:
    path = tmp_path / "tickets.json"
    tracker = tracker_at(path)
    labels = ["ready-for-agent"]
    tracker.seed(
        [
            Ticket(key=f"SCRUM-{n}", summary="crash", status="ready-for-agent", labels=labels)
            for n in (1, 2, 3)
        ]
    )
    await serve(conftest.test_database_url(), path, interval=0, max_polls=1)
    for n in (1, 2, 3):  # max 2 runs, but all three parked at Gate 1, so none was blocked
        assert "adlc-picked" in (await tracker.get(f"SCRUM-{n}")).labels
    assert await (await state_of_local_org()).active() == 0


async def test_pause_stops_intake(tmp_path: Path) -> None:
    path = tmp_path / "tickets.json"
    tracker = tracker_at(path)
    tracker.seed(scenario_tickets(SCENARIO))
    assert await run_cli(["pause"]) == 0
    await serve(conftest.test_database_url(), path, interval=0, max_polls=1)
    assert "adlc-picked" not in (await tracker.get("SCRUM-101")).labels


async def test_a_second_runner_exits_at_start(tmp_path: Path) -> None:
    engine = create_async_engine(conftest.test_database_url())
    async with runner_lock(engine):
        assert await serve(conftest.test_database_url(), tmp_path / "t.json", max_polls=1) == 1
    await engine.dispose()


async def test_without_a_tickets_file_or_jira_settings_serve_says_so_and_exits(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("JIRA_URL", raising=False)
    monkeypatch.delenv("JIRA_PAT", raising=False)
    assert await serve(conftest.test_database_url(), None, max_polls=1) == 1
    assert "set JIRA_URL and JIRA_EMAIL" in capsys.readouterr().out

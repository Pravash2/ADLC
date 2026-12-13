from pathlib import Path

from adlc.adapters.errors.fixture import FixtureErrorSource
from adlc.adapters.logs.fixture import FixtureLogSource

SCENARIO = Path(__file__).resolve().parents[2] / "fixtures/scenarios/coverage-keyerror"


async def test_an_event_is_found_by_its_error_id() -> None:
    event = await FixtureErrorSource(SCENARIO).get("DEMO-1")
    assert event is not None
    assert event.release == "1.4.2"
    assert [f.file for f in event.frames][1] == "src/answer.ts"


async def test_an_unknown_error_id_gives_none() -> None:
    assert await FixtureErrorSource(SCENARIO).get("NOPE-1") is None


async def test_the_log_lines_come_back_as_log_lines() -> None:
    errors = FixtureErrorSource(SCENARIO)
    event = await errors.get("DEMO-1")
    assert event is not None
    logs = await FixtureLogSource(SCENARIO).logs_for(event)
    assert len(logs) == 4
    assert logs[-1].trace_id == "t-9"

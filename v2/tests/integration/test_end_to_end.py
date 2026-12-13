"""Phase 11.1: the whole harness on the demo world. Real runner, Postgres, git and Docker
sandbox; only the model's answers are recorded.

The single exits each have their own faster tests; the last test here fails if one is added
without any.
"""

import importlib.util
from decimal import Decimal
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from adlc.adapters.tracker.file import FileTracker
from adlc.cli import run_cli
from adlc.core.settings import load_settings
from adlc.graph.runner import thread_config
from adlc.graph.state import EXITS
from adlc.llm.mock import MockLLM
from adlc.llm.types import Message
from adlc.serve import serve
from adlc.wiring import open_harness
from tests import conftest
from tests.gitrepo import git
from tests.integration.test_gateway_box import gateway_built

V2 = Path(__file__).parents[2]
KEY = "SCRUM-201"
needs_docker = pytest.mark.skipif(not gateway_built(), reason="the images are not built")


def demo_module() -> ModuleType:
    spec = importlib.util.spec_from_file_location("adlc_demo", V2 / "scripts/demo.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class ProcessDied(BaseException):
    """Stands in for the process being killed: nothing in the harness may catch it."""


class World:
    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.sent: list[tuple[str, str]] = []  # (stage, everything the model was given)
        self.attempts = 0
        self.crash_next_fix = False

    @property
    def tracker(self) -> FileTracker:
        return FileTracker(self.folder / "tickets.json", "ready-for-agent", "ready-for-agent")

    async def fresh_threads(self) -> None:
        async with open_harness(conftest.test_database_url(), load_settings()) as harness:
            for key in (KEY, "SCRUM-202"):
                await harness.saver.adelete_thread(key)
            for service in harness.config.services:
                for _, entry, _ in await harness.memory.entries(service):
                    await harness.memory.forget(service, entry)

    async def state(self) -> dict[str, Any]:
        async with open_harness(conftest.test_database_url(), load_settings()) as harness:
            saved = await harness.graph_for(KEY).aget_state(thread_config(KEY))
            return dict(saved.values)

    async def serve_once(self) -> None:
        url = conftest.test_database_url()
        assert await serve(url, None, interval=0, max_polls=1) == 0


@pytest.fixture
async def world(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, session: object) -> World:
    demo = demo_module()
    folder = tmp_path / "demo"
    demo.DEMO = folder
    demo.build_files()
    env = demo.environment() | {"DATABASE_URL": conftest.test_database_url()}
    for name, value in env.items():
        if name.startswith(("ADLC_", "JIRA_", "LANGFUSE_", "ALERT_", "DATABASE_")):
            monkeypatch.setenv(name, value)
    monkeypatch.setenv("ADLC_TEST_DB", "adlc_test")
    built = World(folder)
    real_step, real_json = MockLLM.step, MockLLM.complete_json

    def note(key: str, system: str, messages: list[Message]) -> None:
        built.sent.append((key, system + "".join(m.content for m in messages)))

    async def step(self: MockLLM, key: str, system: str, messages: list[Message], *rest: Any):
        note(key, system, messages)
        reply = await real_step(self, key, system, messages, *rest)
        if key == "fix":
            if len(messages) == 1:
                if built.crash_next_fix:
                    built.crash_next_fix = False
                    raise ProcessDied  # in the middle of a fix
                built.attempts += 1
            for call in reply.tool_calls:  # the first attempt gets the fix wrong
                if call.name == "edit_file" and built.attempts == 1:
                    call.arguments["new"] = '    return ANSWERS.get(question_id, "?")'
        return reply

    async def complete_json(
        self: MockLLM, key: str, system: str, messages: list[Message], *rest: Any
    ):
        note(key, system, messages)
        return await real_json(self, key, system, messages, *rest)

    monkeypatch.setattr(MockLLM, "step", step)
    monkeypatch.setattr(MockLLM, "complete_json", complete_json)
    await built.fresh_threads()
    return built


@needs_docker
async def test_ticket_to_merged_fix(world: World, capsys: pytest.CaptureFixture[str]) -> None:
    await world.serve_once()
    assert f"{KEY}: waiting at rca" in capsys.readouterr().out
    assert await run_cli(["approve", KEY, "--by", "sam"]) == 0
    assert "gate 'merge'" in capsys.readouterr().out

    state = await world.state()
    first, second = state["attempts"]
    assert not first["tests_passed"] and second["tests_passed"] and not second["violations"]
    patch = (world.folder / f"prs/{KEY}.patch").read_text()
    assert 'ANSWERS.get(question_id, "")' in patch and "tests/test_answers.py" in patch
    assert (world.folder / f"prs/{KEY}.md").exists()
    git(world.folder / "repo", "apply", "--check", str(world.folder / f"prs/{KEY}.patch"))

    assert await run_cli(["merge", KEY, "--by", "sam"]) == 0
    assert (await world.tracker.get(KEY)).status == "Done"
    spent = sum(Decimal(v) for v in (await world.state())["spent"].values())
    assert 0 < spent < 2
    assert await run_cli(["memory", "list"]) == 0
    assert f"fix   {KEY}" in capsys.readouterr().out
    other = await world.tracker.get("SCRUM-202")  # no error id: handed back
    assert "adlc-exit" in other.labels and "adlc-picked" not in other.labels

    everything = "".join(text for _, text in world.sent)
    assert "priya.sharma@example.com" not in everything and "98765 43210" not in everything
    fix_text = "".join(text for stage, text in world.sent if stage == "fix")
    assert fix_text and "Users get a 500" not in fix_text  # never the ticket's own words
    assert git(world.folder / "repo", "status", "--porcelain") == ""


@needs_docker
async def test_a_restart_in_the_middle_of_a_fix(
    world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    await world.serve_once()
    world.crash_next_fix = True
    with pytest.raises(ProcessDied):
        await run_cli(["approve", KEY, "--by", "sam"])
    capsys.readouterr()
    await world.serve_once()  # the runner comes back and carries on
    assert f"recovered {KEY}" in capsys.readouterr().out
    assert (await world.state())["pr"]["branch"].startswith(f"adlc/{KEY}")


def test_every_exit_has_a_test() -> None:
    tests = "".join(
        p.read_text() for p in (V2 / "tests").rglob("test_*.py") if p.name != Path(__file__).name
    )
    missing = [reason for reason in EXITS if reason not in tests]
    assert not missing, f"exits with no test: {missing}"

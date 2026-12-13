"""The OpenAI path end to end in real Docker: the agent loop on the host, every tool in a box
with no network, then the same clean-box checks. Only the model is pretend."""

import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import httpx
import pytest
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from adlc.core.config import load_config
from adlc.fakes import FakeTracker
from adlc.fix.loop_fixer import LoopFixer
from adlc.graph.build import build_graph
from adlc.graph.state import Deps
from adlc.llm.base import LLM
from adlc.llm.openai import OpenAILLM, make_client
from tests.gitrepo import git
from tests.integration.test_docker_fixer import TEST, make_repo
from tests.integration.test_gateway_box import current_gateway_image, gateway_built  # noqa: F401

pytestmark = pytest.mark.skipif(not gateway_built(), reason="the images are not built")


class Model:
    """Attempt 1 writes the test but a wrong fix; attempt 2 gets it right."""

    def __init__(self) -> None:
        self.outputs: list[str] = []

    def handle(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        prompt = body["input"][0]["content"]
        fixed = '""' if "did not pass" in prompt else '"?"'
        results = [i for i in body["input"] if i.get("type") == "function_call_output"]
        self.outputs += [r["output"] for r in results[-1:]]
        script: list[tuple[str, dict[str, Any]]] = [
            ("read_file", {"path": "app/lookup.py"}),
            ("write_file", {"path": "tests/test_lookup.py", "content": TEST}),
            (
                "edit_file",
                {
                    "path": "app/lookup.py",
                    "old": "return TABLE[key]",
                    "new": f"return TABLE.get(key, {fixed})",
                },
            ),
            ("run_tests", {"files": ["app/lookup.py"]}),
        ]
        if len(results) < len(script):
            name, args = script[len(results)]
            item = {
                "type": "function_call",
                "call_id": f"c{len(results)}",
                "name": name,
                "arguments": json.dumps(args),
            }
        else:
            part = {"type": "output_text", "text": "finished"}
            item = {"type": "message", "content": [part]}
        usage = {"input_tokens": 100, "output_tokens": 20}
        return httpx.Response(200, json={"status": "completed", "output": [item], "usage": usage})


async def test_attempt_1_fails_attempt_2_passes(tmp_path: Path) -> None:
    repo, _ = make_repo(tmp_path)
    config = load_config().with_models("openai")
    service = config.services["mobile-app"].model_copy(
        update={
            "repo_path": repo,
            "toolchain": None,
            "target_branch": "main",
            "accept_reports": False,
        }
    )
    config = config.model_copy(update={"services": config.services | {"mobile-app": service}})
    model = Model()

    @asynccontextmanager
    async def session() -> AsyncIterator[LLM]:
        async with make_client("fake", transport=httpx.MockTransport(model.handle)) as client:
            yield OpenAILLM(client, config.models["fix"].model, "medium")

    assert config.sandbox_image
    commands = config.commands("python")
    fixer = LoopFixer(
        image=config.sandbox_image,
        model=config.models["fix"],
        api_key="",
        test_command=commands["tests"],
        lint_command=commands["lint"],
        minutes=3,
        session=session,
    )
    deps = Deps(config=config, llms={}, tracker=FakeTracker(), fixer=fixer)
    app = build_graph(deps, InMemorySaver())
    thread: Any = {"configurable": {"thread_id": "BUG-8"}}
    ticket = {"key": "BUG-8", "summary": "crash", "status": "ready-for-agent"}
    await app.ainvoke({"ticket": ticket}, thread)
    state = await app.ainvoke(Command(resume={"approve": True, "by": "sam"}), thread)

    first, second = state["attempts"]
    assert not first["tests_passed"] and first["stopped"] == "done", first
    assert second["tests_passed"] and second["lint_passed"] and not second["violations"], second
    assert 'return TABLE.get(key, "")' in state["patch"]
    assert float(state["spent"]["fix"]) > 0
    assert any("1 passed" in out for out in model.outputs), model.outputs
    assert git(repo, "status", "--porcelain") == ""

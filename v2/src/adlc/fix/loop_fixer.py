"""The fixer for models other than Claude's Agent SDK (OpenAI). Same box, same checks.

The agent loop runs on the host and each tool call is carried out inside a box with no network.
The API key stays on the host: it is never in the box, so it needs no gateway.

`check` is inherited unchanged, so a patch is judged the same way whoever wrote it.
"""

import asyncio
import json
import subprocess
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from adlc.agent.context import MAX_CONTEXT_TOKENS, compact
from adlc.agent.loop import LoopResult, StopReason, Tool, run_loop
from adlc.core.config import Caps
from adlc.core.cost import Budget, Deadline
from adlc.fix.docker_fixer import RUNNER_HOME, DockerFixer, runner_tar
from adlc.fix.types import AgentRun, FixJob, Stopped
from adlc.llm.base import LLM, LLMError
from adlc.llm.types import Message, ToolSpec
from adlc.sandbox.docker import SandboxError, docker, docker_sandbox

Session = Callable[[], AbstractAsyncContextManager[LLM]]
STOPPED: dict[StopReason, Stopped] = {
    StopReason.done: "done",
    StopReason.max_steps: "max_steps",
    StopReason.budget: "budget",
    StopReason.deadline: "timeout",
    StopReason.context: "error",
}


def spec(name: str, description: str, **fields: str) -> ToolSpec:
    """A tool whose arguments are all required: `fields` maps name to JSON type."""
    properties: dict[str, Any] = {
        key: {"type": "array", "items": {"type": "string"}} if kind == "array" else {"type": kind}
        for key, kind in fields.items()
    }
    parameters = {"type": "object", "properties": properties, "required": list(fields)}
    return ToolSpec(name=name, description=description, parameters=parameters)


SPECS = [
    spec("list_files", "List every file in the repository."),
    spec("read_file", "Read one file. Paths are relative to the repository.", path="string"),
    spec("search", "Find lines that contain this exact text.", text="string"),
    spec("write_file", "Create or replace a file.", path="string", content="string"),
    spec(
        "edit_file",
        "Replace `old`, which must appear exactly once, with `new`.",
        path="string",
        old="string",
        new="string",
    ),
    spec("run_tests", "Run the tests that belong to these files.", files="array"),
    spec("run_lint", "Lint these files.", files="array"),
]


@dataclass
class BoxTool:
    spec: ToolSpec
    box: str
    payload: dict[str, Any]
    steps: list[str]
    seconds: int = 360

    async def run(self, arguments: dict[str, Any]) -> str:
        self.steps.append(self.spec.name)
        request = json.dumps(self.payload | {"tool": self.spec.name, "args": arguments})
        argv = [
            "docker", "exec", "-i", "--workdir", "/work", "--env", f"PYTHONPATH={RUNNER_HOME}",
            self.box, "timeout", "-k", "5", str(self.seconds), "python", "-m", "adlc.fix.exec",
        ]  # fmt: skip
        done = await asyncio.to_thread(
            subprocess.run,
            argv,
            input=request.encode(),
            capture_output=True,
            timeout=self.seconds + 30,
        )
        try:
            reply = json.loads(done.stdout.decode(errors="replace").splitlines()[-1])
            return str(reply["text"]) if reply["ok"] else f"error: {reply['text']}"
        except (ValueError, KeyError, IndexError):
            return f"error: the tool did not answer (exit code {done.returncode})"


def attempt_caps(cap: Decimal) -> Caps:
    """Caps for one attempt: only the money this attempt may spend matters here."""
    return Caps(
        rca_steps=0, rca_usd=Decimal(0), rca_minutes=0, fix_steps=0, fix_attempts=0,
        fix_usd=cap, fix_minutes=0, run_usd=cap, day_usd=cap, max_concurrent_runs=1,
    )  # fmt: skip


@dataclass(frozen=True, kw_only=True)
class LoopFixer(DockerFixer):
    session: Session  # a fresh model client: this runs on its own event loop

    def attempt(self, job: FixJob) -> AgentRun:
        return asyncio.run(self.using(job.setup)._attempt(job))

    async def _attempt(self, job: FixJob) -> AgentRun:
        budget = Budget(attempt_caps(job.cap_usd))
        steps: list[str] = []
        loop: LoopResult | None = None
        note, patch = "", ""
        payload = {
            "test_command": list(self.test_command),
            "lint_command": list(self.lint_command),
            "network_tests": list(self.network_tests),
            "toolchain": self.toolchain,
        }
        seconds = self.minutes * 60
        with docker_sandbox(job.repo, job.sha, {}, self.image, wall_seconds=seconds + 300) as box:
            docker("exec", "-i", box.name, "tar", "-x", "-C", "/tmp", input=runner_tar())
            tools: list[Tool] = [BoxTool(s, box.name, payload, steps) for s in SPECS]
            try:
                async with self.session() as llm:
                    loop = await run_loop(
                        llm=llm,
                        key="fix",
                        stage="fix",
                        system=job.system,
                        messages=[Message(role="user", content=job.prompt, cache_point=True)],
                        tools=tools,
                        prices=self.model.prices,
                        budget=budget,
                        deadline=Deadline("fix", self.minutes),
                        max_steps=self.max_turns,
                        max_tokens=self.model.max_tokens,
                        prepare=compact,
                        max_context_tokens=MAX_CONTEXT_TOKENS,
                    )
            except LLMError as error:  # what was spent before it still counts
                note = str(error)
            try:
                patch = box.diff()
            except SandboxError as error:  # too big, or unsafe files: nothing is taken
                note = str(error)
        spent = budget.spent.get("fix", Decimal(0))
        if loop is None:
            return AgentRun(patch, "error", spent, note=note, steps=steps[:100])
        return AgentRun(
            patch,
            STOPPED[loop.stop],
            spent,
            loop.usage,
            loop.steps,
            note or loop.text[:500],
            steps[:100],
        )

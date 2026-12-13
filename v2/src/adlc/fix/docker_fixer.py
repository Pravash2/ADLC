"""The real fixer: an agent box behind the gateway, then clean boxes to check its work.

    attempt:  gateway + box  ->  Agent SDK session  ->  the host reads the diff
    check:    box A: unchanged code          which tests are already red?      (7.11 baseline)
              box B: unchanged code + tests  does the new test fail?           (7.11 fail-to-pass)
              box C: the whole patch         related tests and lint green?     (7.10)

Boxes A to C have no network and the agent never touched them, so it cannot fake a result.
"""

import io
import json
import subprocess
import tarfile
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from decimal import Decimal
from pathlib import Path
from typing import Any, Self, cast

from adlc.core.config import ModelConfig
from adlc.fix.toolchains import TOOLCHAINS, Toolchain
from adlc.fix.types import AgentRun, Checks, FixJob, Setup, Stopped
from adlc.guards.diff import FileDiff, parse_diff
from adlc.llm.types import Usage
from adlc.sandbox.base import TIMED_OUT, CommandResult
from adlc.sandbox.docker import SandboxError, docker, docker_sandbox
from adlc.sandbox.gateway import SANDBOX_NETWORK, model_gateway
from adlc.sandbox.local import box_env, git

SRC = Path(__file__).resolve().parents[2]  # the folder that holds the `adlc` package
RUNNER_FILES = (
    "__init__.py",
    "fix/__init__.py",
    "fix/toolchains.py",
    "fix/tools.py",
    "fix/box.py",
    "fix/runner.py",
    "fix/exec.py",
)
RUNNER_HOME = "/tmp/adlc-runner"
RESULT = "ADLC_RESULT "
OUTPUT_LIMIT = 4000


def runner_tar() -> bytes:
    """Just the files the box needs. Nothing else of ours goes in."""
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w") as tar:
        for name in RUNNER_FILES:
            tar.add(SRC / "adlc" / name, arcname=f"adlc-runner/adlc/{name}")
    return out.getvalue()


def parse_report(output: str) -> dict[str, Any]:
    for line in reversed(output.splitlines()):
        if line.startswith(RESULT):
            try:
                report = json.loads(line.removeprefix(RESULT))
            except ValueError:
                break
            if isinstance(report, dict):
                return report
    return {"note": output[-500:]}


def read_spend(log: str) -> tuple[Decimal, Usage, bool]:
    """From the gateway's own log: money spent, tokens, and whether it refused for money."""
    usd, usage, refused = Decimal(0), Usage(), False
    names = {
        "input_tokens": "input",
        "output_tokens": "output",
        "cache_creation_input_tokens": "cache_write",
        "cache_read_input_tokens": "cache_read",
    }
    totals = dict.fromkeys(names.values(), 0)
    for line in log.splitlines():
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if entry.get("event") == "call":
            usd += Decimal(entry.get("usd", "0"))
            for name, ours in names.items():
                totals[ours] += int(entry.get(name, 0))
        refused = refused or (entry.get("event") == "refused" and entry.get("status") == "402")
    usage = Usage(**totals)
    return usd, usage, refused


@dataclass(frozen=True)
class DockerFixer:
    image: str  # the sandbox image, pinned by ID
    model: ModelConfig
    api_key: str = field(repr=False)
    test_command: Sequence[str]
    lint_command: Sequence[str]
    network_tests: Sequence[str] = ()
    max_turns: int = 25
    minutes: int = 20
    upstream: str = ""  # where the gateway sends calls; empty = the real API
    egress: str = "bridge"
    toolchain: str = "python"

    def using(self, setup: Setup | None) -> Self:
        """This fixer with one service's image, commands and language."""
        if setup is None:
            return self
        return replace(
            self,
            image=setup.image,
            toolchain=setup.toolchain,
            test_command=setup.test_command,
            lint_command=setup.lint_command,
        )

    @property
    def chain(self) -> Toolchain:
        return TOOLCHAINS[self.toolchain]

    def attempt(self, job: FixJob) -> AgentRun:
        return self.using(job.setup)._agent_run(job)

    def _agent_run(self, job: FixJob) -> AgentRun:
        seconds = self.minutes * 60
        with model_gateway(
            api_key=self.api_key,
            model=self.model.model,
            prices=self.model.prices,
            cap_usd=job.cap_usd,
            upstream=self.upstream,
            egress=self.egress,
        ) as gateway:
            with docker_sandbox(
                job.repo, job.sha, {}, self.image,
                network=SANDBOX_NETWORK, wall_seconds=seconds + 300,
            ) as box:  # fmt: skip
                docker("exec", "-i", box.name, "tar", "-x", "-C", "/tmp", input=runner_tar())
                payload = {
                    "system": job.system,
                    "prompt": job.prompt,
                    "model": self.model.model,
                    "max_tokens": self.model.max_tokens,
                    "max_turns": self.max_turns,
                    "base_url": gateway.url,
                    "test_command": list(self.test_command),
                    "lint_command": list(self.lint_command),
                    "network_tests": list(self.network_tests),
                    "toolchain": self.toolchain,
                }
                code, output = self._session(box.name, payload, seconds)
                report = parse_report(output)
                try:
                    patch = box.diff()
                except SandboxError as error:  # too big, or unsafe files: nothing is taken
                    patch, report = "", {"note": str(error)}
            usd, usage, out_of_money = read_spend(gateway.logs())
        stopped = cast(Stopped, report.get("stopped", "error"))
        if code == TIMED_OUT:
            stopped = "timeout"
        elif out_of_money:
            stopped = "budget"
        elif stopped not in ("done", "max_steps"):
            stopped = "error"
        steps = [str(step) for step in report.get("steps", [])][:100]
        return AgentRun(
            patch, stopped, usd, usage, int(report.get("turns", 0)), str(report.get("note", "")),
            steps,
        )  # fmt: skip

    def _session(self, name: str, payload: dict[str, Any], seconds: int) -> tuple[int, str]:
        argv = [
            "docker", "exec", "-i", "--workdir", "/work", "--env", f"PYTHONPATH={RUNNER_HOME}",
            name, "timeout", "-k", "5", str(seconds), "python", "-m", "adlc.fix.runner",
        ]  # fmt: skip
        try:
            done = subprocess.run(
                argv,
                input=json.dumps(payload).encode(),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                timeout=seconds + 30,
            )
        except subprocess.TimeoutExpired:
            return TIMED_OUT, ""
        return done.returncode, done.stdout.decode("utf-8", errors="replace")

    def check(
        self,
        repo: Path,
        sha: str,
        patch: str,
        files_to_change: Sequence[str],
        setup: Setup | None = None,
    ) -> Checks:
        return self.using(setup)._judge(repo, sha, patch, files_to_change)

    def _judge(self, repo: Path, sha: str, patch: str, files_to_change: Sequence[str]) -> Checks:
        chain = self.chain
        files = parse_diff(patch)
        new_tests = [f.path for f in files if chain.is_test_file(f.path) and not f.deleted]
        before = self._files_at(repo, sha)
        deleted = {f.path for f in files if f.deleted}
        all_tests = sorted(
            p for p in (set(before) | set(new_tests)) - deleted if chain.is_test_file(p)
        )  # fmt: skip
        changed = [f.path for f in files if not f.deleted]
        tests = chain.related_tests([*files_to_change, *changed], all_tests)
        violations: list[str] = []

        already_red = self._baseline(repo, sha, [t for t in tests if t in before])
        if not new_tests:
            violations.append("no reproducing test: add a test that fails without the fix")
        else:
            violations += self._fail_to_pass(repo, sha, files, new_tests, already_red)

        # left out: tests that were red before. A whole file the agent edited is never left out.
        leave_out = sorted(i for i in already_red if i not in new_tests)
        lint_files = [p for p in changed if chain.lintable(p)]
        test_command = self._tests(tests, leave_out) if tests else None
        commands = {}
        if test_command:
            commands["tests"] = test_command
        if lint_files:
            commands["lint"] = self._lint(lint_files)
        # no related test file is a failure; related tests that all need the network are not
        no_run = CommandResult(0, "") if tests else CommandResult(1, "no related test file")
        with docker_sandbox(repo, sha, commands, self.image, patch=patch) as box:
            test_run = box.run("tests") if test_command else no_run
            lint_run = box.run("lint") if lint_files else CommandResult(0, "")
        lint_passed = lint_run.ok
        old_files = [p for p in lint_files if p in before]
        if not lint_passed and old_files:  # were these errors there already?
            earlier = self._lint_before(repo, sha, old_files)
            lint_passed = chain.lint_excused(lint_run.exit_code, earlier, lint_run.output)
        skipped_some = bool(leave_out or self.network_tests)
        return Checks(
            tests_passed=test_run.ok
            or chain.nothing_ran(test_run.exit_code, test_run.output, skipped_some)
            or chain.excused(test_run.exit_code, test_run.output, already_red, new_tests),
            lint_passed=lint_passed,
            test_output=test_run.output[-OUTPUT_LIMIT:],
            lint_output=lint_run.output[-OUTPUT_LIMIT:],
            violations=violations,
        )

    def _lint(self, files: Sequence[str]) -> list[str]:
        command = list(self.lint_command)
        if command and command[-1] == ".":
            command = command[:-1]
        return [*command, "--", *files]

    def _lint_before(self, repo: Path, sha: str, files: Sequence[str]) -> str:
        with docker_sandbox(repo, sha, {"lint": self._lint(files)}, self.image) as box:
            return box.run("lint").output

    def _tests(self, tests: Sequence[str], red: Sequence[str]) -> list[str] | None:
        args = self.chain.test_args(tests, self.network_tests, red)
        return None if args is None else [*self.test_command, *args]

    def _files_at(self, repo: Path, sha: str) -> list[str]:
        with tempfile.TemporaryDirectory(prefix="adlc-ls-") as home:
            output = git(repo, box_env(Path(home)), "ls-tree", "-r", "-z", "--name-only", sha)
        return [name for name in output.split("\0") if name]

    def _baseline(self, repo: Path, sha: str, tests: Sequence[str]) -> set[str]:
        command = self._tests(tests, []) if tests else None
        if command is None:
            return set()
        with docker_sandbox(repo, sha, {"tests": command}, self.image) as box:
            return self.chain.failed_ids(box.run("tests").output)

    def _fail_to_pass(
        self,
        repo: Path,
        sha: str,
        files: Sequence[FileDiff],
        new_tests: Sequence[str],
        already_red: set[str],
    ) -> list[str]:
        only_tests = "".join(f.text for f in files if self.chain.is_test_file(f.path))
        command = self._tests(new_tests, [])
        if command is not None:
            with docker_sandbox(repo, sha, {"tests": command}, self.image, patch=only_tests) as box:
                result = box.run("tests")
            failed = self.chain.failed_ids(result.output) - already_red
            if self.chain.reproduces(result.exit_code) and failed:
                return []
        return ["no reproducing test: the new test does not fail on the unchanged code"]

"""What the graph asks of a fixer, and what it gets back. (steps 7.7 to 7.11)"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Literal, Protocol

from adlc.core.config import Service
from adlc.llm.types import Usage

Stopped = Literal["done", "max_steps", "budget", "timeout", "error"]


@dataclass(frozen=True)
class Setup:
    """How to build, test and lint one service."""

    toolchain: str  # a key of TOOLCHAINS
    image: str
    test_command: tuple[str, ...]
    lint_command: tuple[str, ...]


def setup_for(service: Service) -> Setup | None:
    """None: the service names no toolchain, so the fixer's own Python defaults apply."""
    if service.toolchain is None or service.sandbox_image is None:
        return None

    def fill(command: list[str]) -> tuple[str, ...]:
        return tuple(part.replace("{python}", "python") for part in command)

    return Setup(
        service.toolchain,
        service.sandbox_image,
        fill(service.test_command),
        fill(service.lint_command),
    )


@dataclass(frozen=True)
class FixJob:
    repo: Path
    sha: str  # the commit to fix
    system: str
    prompt: str
    cap_usd: Decimal  # what this attempt may spend at most
    setup: Setup | None = None


@dataclass(frozen=True)
class AgentRun:
    patch: str
    stopped: Stopped
    usd: Decimal = Decimal(0)
    usage: Usage = field(default_factory=Usage)
    turns: int = 0
    note: str = ""
    steps: list[str] = field(default_factory=list)  # the tools it used, for the transcript


@dataclass(frozen=True)
class Checks:
    tests_passed: bool
    lint_passed: bool
    test_output: str = ""
    lint_output: str = ""
    violations: list[str] = field(default_factory=list)


class Fixer(Protocol):
    """Both methods block (they run Docker), so call them through asyncio.to_thread."""

    def attempt(self, job: FixJob) -> AgentRun:
        """Let the agent work in a new box; return what it changed."""
        ...

    def check(
        self,
        repo: Path,
        sha: str,
        patch: str,
        files_to_change: Sequence[str],
        setup: Setup | None = None,
    ) -> Checks:
        """Test the patch in clean boxes the agent never touched."""
        ...

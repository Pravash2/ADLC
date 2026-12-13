"""The sandbox port: a throwaway copy of a repo where commands can be run. (step 7.2)

A Protocol, like a TypeScript interface: the local box (here) and the Docker box (step 7.4)
both fit it without inheriting from anything.
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

TIMED_OUT = 124  # the exit codes a Unix shell uses for these two cases
NOT_FOUND = 127


class UnknownCommand(Exception):
    """Someone asked the box to run a command that is not in the catalog."""


# A dataclass, not Pydantic: we build it ourselves, so there is nothing to validate.
@dataclass(frozen=True)
class CommandResult:
    exit_code: int
    output: str  # stdout and stderr together, in the order they were written

    @property
    def ok(self) -> bool:
        return self.exit_code == 0


class Sandbox(Protocol):
    @property
    def path(self) -> Path:
        """Where commands run: the copy of the repo (for Docker, a path inside the box)."""
        ...

    def run(self, name: str) -> CommandResult:
        """Run the catalog command called `name`. UnknownCommand for any other name."""
        ...

    def diff(self) -> str:
        """Everything that changed in the copy since the box was made, as a git diff."""
        ...

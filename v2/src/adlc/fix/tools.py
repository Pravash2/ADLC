"""What the fix agent may do inside the box. (step 7.6)

Runs INSIDE the box, so it imports nothing but the standard library. The Docker box is the
security wall; these rules keep an honest but confused (or tricked) agent on the task.
"""

import subprocess
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from adlc.fix.toolchains import TOOLCHAINS

WORKDIR = Path("/work")
SERVER = "adlc"  # our own tools are named mcp__adlc__<tool>
OWN_TOOLS = (f"mcp__{SERVER}__run_tests", f"mcp__{SERVER}__run_lint")
# The SDK's file tools we allow, and the input that holds each one's path. No Bash, no web.
FILE_TOOLS = {"Read": "file_path", "Edit": "file_path", "Write": "file_path",
              "Grep": "path", "Glob": "path"}  # fmt: skip
OUTPUT_LIMIT = 6000  # characters of test or lint output the model gets back


@dataclass(frozen=True)
class Catalog:
    """The only commands that exist. They come from config, never from the model."""

    test_command: tuple[str, ...]
    lint_command: tuple[str, ...]  # ends with ".", which we swap for the changed files
    network_tests: tuple[str, ...] = ()  # need the network or a live model: never run here
    toolchain: str = "python"  # a key of TOOLCHAINS


@dataclass(frozen=True)
class Outcome:
    ok: bool
    text: str


def path_refusal(raw: str, root: Path = WORKDIR) -> str | None:
    """Why the agent may NOT touch this path, or None if it may.

    The REAL location counts: ".." and links are followed before checking.
    """
    real_root = root.resolve()
    path = (real_root / raw).resolve()
    if not path.is_relative_to(real_root):
        return f"{raw} is outside the repo"
    if ".git" in path.relative_to(real_root).parts or ".git" in PurePosixPath(raw).parts:
        return ".git is off limits"
    return None


def tool_refusal(name: str, tool_input: Mapping[str, object], root: Path = WORKDIR) -> str | None:
    """Checked before EVERY tool call. An allow list: a tool we did not name is refused."""
    if name in OWN_TOOLS:
        return None  # they check their own file list
    if name not in FILE_TOOLS:
        return f"the tool {name} is not available; use run_tests and run_lint to run things"
    path = tool_input.get(FILE_TOOLS[name])
    if path is not None:
        if not isinstance(path, str):
            return "the path must be a string"
        if reason := path_refusal(path, root):
            return reason
    if name == "Glob":  # the pattern is a path too
        pattern = str(tool_input.get("pattern", ""))
        if pattern.startswith("/") or ".." in PurePosixPath(pattern).parts:
            return "the pattern must stay inside the repo"
    return None


def repo_files(files: Sequence[object], root: Path) -> list[str]:
    """The model's file list, checked and made relative. Raises ValueError."""
    root = root.resolve()
    result = []
    for raw in files:
        if not isinstance(raw, str):
            raise ValueError("every file must be a string")
        if reason := path_refusal(raw, root):
            raise ValueError(reason)
        path = (root / raw).resolve()
        if not path.is_file():
            raise ValueError(f"no such file: {raw}")
        name = path.relative_to(root).as_posix()
        if name.startswith("-"):
            raise ValueError(f"a file name may not start with '-': {name}")  # it is an option
        result.append(name)
    return result


def _run(argv: Sequence[str], root: Path, timeout: int) -> tuple[int, str]:
    # Its own small env: the test code the agent wrote gets no model address or key.
    env = {"PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": "/tmp", "PYTHONDONTWRITEBYTECODE": "1"}
    try:
        done = subprocess.run(
            list(argv),  # a list and no shell: a file name is never read as a command
            cwd=root,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            errors="replace",
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return 124, f"timed out after {timeout} seconds"
    except FileNotFoundError:
        return 127, f"command not found: {argv[0]}"
    return done.returncode, done.stdout[-OUTPUT_LIMIT:]


def run_tests(
    files: Sequence[object], catalog: Catalog, root: Path = WORKDIR, timeout: int = 300
) -> Outcome:
    """Run only the tests that belong to the given files."""
    try:
        changed = repo_files(files, root)
    except ValueError as error:
        return Outcome(False, str(error))
    chain = TOOLCHAINS[catalog.toolchain]
    tests = chain.related_tests(changed, chain.find_test_files(root.resolve()))
    if not tests:
        return Outcome(False, f"no test file matches these files; write {chain.test_hint} first")
    args = chain.test_args(tests, catalog.network_tests, ())
    if args is None:
        return Outcome(True, "these tests need the network: skipped")
    code, output = _run([*catalog.test_command, *args], root, timeout)
    skipped = chain.nothing_ran(code, output, bool(catalog.network_tests))
    return Outcome(code == 0 or skipped, f"exit code {code}\n{output}")


def run_lint(
    files: Sequence[object], catalog: Catalog, root: Path = WORKDIR, timeout: int = 300
) -> Outcome:
    """Lint only the given files of this toolchain's language."""
    chain = TOOLCHAINS[catalog.toolchain]
    try:
        sources = [name for name in repo_files(files, root) if chain.lintable(name)]
    except ValueError as error:
        return Outcome(False, str(error))
    if not sources:
        return Outcome(True, "no source files to lint")
    command = catalog.lint_command
    if command and command[-1] == ".":
        command = command[:-1]
    code, output = _run([*command, "--", *sources], root, timeout)
    return Outcome(code == 0, f"exit code {code}\n{output}")

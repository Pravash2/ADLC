"""Everything about the fix step that differs between languages, and nothing else.

A service picks one with `toolchain:` in adlc.yaml. The repo never chooses for itself, so a
repo cannot decide what runs. To add a language: one class here and one sandbox image.

Runs on the host AND inside the box, so it imports only the standard library.
"""

import re
from collections import Counter
from collections.abc import Collection, Sequence
from pathlib import Path, PurePosixPath
from typing import Protocol  # like a TypeScript `interface`: no `extends` needed to match


class Toolchain(Protocol):
    test_hint: str  # where a new test goes, shown to the agent

    def is_test_file(self, path: str) -> bool: ...

    def related_tests(self, changed: Sequence[str], test_files: Sequence[str]) -> list[str]:
        """The test files to run for these changed files. All paths relative to the repo."""
        ...

    def find_test_files(self, root: Path) -> list[str]: ...

    def expected_test(self, file: str) -> str: ...

    def lintable(self, path: str) -> bool: ...

    def test_args(
        self, tests: Sequence[str], network: Sequence[str], red: Sequence[str]
    ) -> list[str] | None:
        """What to add to the test command. `network` never runs; `red` failed before the
        change. None means there is nothing left to run."""
        ...

    def nothing_ran(self, code: int, output: str, skipped_some: bool) -> bool:
        """Everything was left out on purpose: skipped, not failed."""
        ...

    def failed_ids(self, output: str) -> set[str]: ...

    def reproduces(self, code: int) -> bool:
        """Could this exit code mean "the new test fails without the fix"?"""
        ...

    def excused(self, code: int, output: str, red: set[str], edited: Collection[str]) -> bool:
        """Red, but only with failures that were there before the change."""
        ...

    def lint_excused(self, code: int, before: str, after: str) -> bool:
        """Lint fails, but with nothing the change added."""
        ...


def _by_name(
    changed: Sequence[str], test_files: Sequence[str], pattern: dict[str, str]
) -> list[str]:
    """A changed test file picks itself; a source file picks the tests named after it."""
    wanted = {name for name in changed if name in test_files}
    for name in changed:
        path = PurePosixPath(name)
        if template := pattern.get(path.suffix):
            matches = re.compile(template.format(stem=re.escape(path.stem)))
            wanted |= {t for t in test_files if matches.fullmatch(PurePosixPath(t).name)}
    return sorted(wanted)


class Python:
    test_hint = "tests/test_<name>.py"
    NO_TESTS_COLLECTED = 5  # pytest's exit code
    FAILED_LINE = re.compile(r"^(?:FAILED|ERROR) (.+?)(?: - .*)?$", re.MULTILINE)

    def is_test_file(self, path: str) -> bool:
        parts = PurePosixPath(path).parts
        name = parts[-1] if parts else ""
        return "tests" in parts[:-1] and name.startswith("test_") and name.endswith(".py")

    def related_tests(self, changed: Sequence[str], test_files: Sequence[str]) -> list[str]:
        return _by_name(changed, test_files, {".py": r"test_{stem}\.py"})

    def find_test_files(self, root: Path) -> list[str]:
        found = (p.relative_to(root).as_posix() for p in root.rglob("test_*.py") if p.is_file())
        return sorted(name for name in found if self.is_test_file(name))

    def expected_test(self, file: str) -> str:
        path = PurePosixPath(file)
        return file if path.name.startswith("test_") else f"tests/test_{path.stem}.py"

    def lintable(self, path: str) -> bool:
        return path.endswith(".py")

    def test_args(
        self, tests: Sequence[str], network: Sequence[str], red: Sequence[str]
    ) -> list[str] | None:
        return [*(f"--deselect={item}" for item in (*network, *red)), *tests]

    def nothing_ran(self, code: int, output: str, skipped_some: bool) -> bool:
        return skipped_some and code == self.NO_TESTS_COLLECTED and "deselected" in output

    def failed_ids(self, output: str) -> set[str]:
        return set(self.FAILED_LINE.findall(output))

    def reproduces(self, code: int) -> bool:
        return code in (1, 2)  # 1: a test failed. 2: it could not even be imported.

    def excused(self, code: int, output: str, red: set[str], edited: Collection[str]) -> bool:
        return False  # old failures are deselected, so any red here is new

    def lint_excused(self, code: int, before: str, after: str) -> bool:
        return False


JS_SUFFIXES = (".js", ".jsx", ".ts", ".tsx")
NOT_LOADED = "Test suite failed to run"  # jest's words for a file that could not be imported


class Node:
    """Jest and ESLint: React, React Native, plain Node."""

    test_hint = "__tests__/<name>.test.ts"
    FILE_LINE = re.compile(r"^\s*(PASS|FAIL)\s+(\S+)")
    TEST_LINE = re.compile(r"^\s*● (.+?)\s*$")
    LINT_ERROR = re.compile(r"^\s+\d+:\d+\s+error\s+(.+?)\s*$")

    def is_test_file(self, path: str) -> bool:
        parts = PurePosixPath(path).parts
        name = parts[-1] if parts else ""
        if "node_modules" in parts or not name.endswith(JS_SUFFIXES):
            return False
        return "__tests__" in parts[:-1] or bool(re.search(r"\.(test|spec)\.[jt]sx?$", name))

    def related_tests(self, changed: Sequence[str], test_files: Sequence[str]) -> list[str]:
        template = r"{stem}\.(test|spec)\.[jt]sx?"
        return _by_name(changed, test_files, dict.fromkeys(JS_SUFFIXES, template))

    def find_test_files(self, root: Path) -> list[str]:
        found = (p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file())
        return sorted(name for name in found if self.is_test_file(name))

    def expected_test(self, file: str) -> str:
        if self.is_test_file(file):
            return file
        path = PurePosixPath(file)
        suffix = path.suffix if path.suffix in JS_SUFFIXES else ".ts"
        return f"__tests__/{path.stem}.test{suffix}"

    def lintable(self, path: str) -> bool:
        return path.endswith(JS_SUFFIXES)

    def test_args(
        self, tests: Sequence[str], network: Sequence[str], red: Sequence[str]
    ) -> list[str] | None:
        # Jest cannot leave out one test by name, so old failures run and are excused instead.
        keep = [t for t in tests if t not in network]
        return ["--runTestsByPath", *keep] if keep else None

    def nothing_ran(self, code: int, output: str, skipped_some: bool) -> bool:
        return False  # test_args returns None instead

    def failed_ids(self, output: str) -> set[str]:
        """ "FAIL a.test.ts" gives "a.test.ts"; each "● name" under it "a.test.ts › name"."""
        found: set[str] = set()
        current = ""
        for line in output.splitlines():
            if header := self.FILE_LINE.match(line):
                current = header[2] if header[1] == "FAIL" else ""
                if current:
                    found.add(current)
            elif current and (title := self.TEST_LINE.match(line)) and title[1] != "Console":
                found.add(f"{current} › {title[1]}")
        return found

    def reproduces(self, code: int) -> bool:
        return code == 1

    def excused(self, code: int, output: str, red: set[str], edited: Collection[str]) -> bool:
        failed = self.failed_ids(output)
        # a test file the agent edited must at least load, whatever it did before
        broken = any(f"{name} › {NOT_LOADED}" in failed for name in edited)
        return code == 1 and bool(failed) and failed <= red and not broken

    def lint_errors(self, output: str) -> Counter[tuple[str, str]]:
        """ESLint's errors as (file, message and rule). Line numbers move, so they are left out."""
        found: Counter[tuple[str, str]] = Counter()
        file = ""
        for line in output.splitlines():
            if error := self.LINT_ERROR.match(line):
                found[file, " ".join(error[1].split())] += 1
            elif line.startswith("/"):
                file = line.strip()
        return found

    def lint_excused(self, code: int, before: str, after: str) -> bool:
        errors = self.lint_errors(after)
        # a Counter minus a Counter keeps only what there is more of now
        return code == 1 and bool(errors) and not errors - self.lint_errors(before)


PYTHON: Toolchain = Python()
NODE: Toolchain = Node()
TOOLCHAINS: dict[str, Toolchain] = {"python": PYTHON, "node": NODE}

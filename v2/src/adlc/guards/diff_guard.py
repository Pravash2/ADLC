"""Rules a patch must pass before any of it is run or sent anywhere. (step 7.8)

Runs on the host and only reads text. Every message is shown to the next attempt, so it says
what to do differently.
"""

import re
from collections.abc import Sequence
from fnmatch import fnmatchcase
from pathlib import PurePosixPath

from adlc.core.config import DiffRules
from adlc.guards.diff import FileDiff, is_test_file

SKIPS = re.compile(
    r"pytest\.(mark\.)?(skip|skipif|xfail)\b|unittest\.skip"
    r"|\b(it|test|describe)\.(skip|only|todo)\b|\b(xit|xdescribe|fit)\("
)
TEST_NAME = re.compile(r"^\s*(?:async\s+)?def (test_\w+)|^\s*(?:it|test)\(\s*['\"`](.+?)['\"`]")


def is_blocked(path: str, patterns: Sequence[str]) -> bool:
    """A pattern matches from the top of the repo or from any folder below it."""
    return any(fnmatchcase(path, p) or fnmatchcase(path, f"*/{p}") for p in patterns)


def is_allowed(path: str, files_to_change: Sequence[str]) -> bool:
    """A listed file, or the test file that belongs to one."""
    if path in files_to_change:
        return True
    if not is_test_file(path):
        return False
    name = PurePosixPath(path).name
    stems = [PurePosixPath(file).stem for file in files_to_change]
    return any(
        name == f"test_{stem}.py" or re.fullmatch(rf"{re.escape(stem)}\.(test|spec)\.[jt]sx?", name)
        for stem in stems
    )


def _test_names(lines: Sequence[str]) -> set[str]:
    return {m.group(1) or m.group(2) for line in lines if (m := TEST_NAME.match(line))}


def diff_violations(
    files: Sequence[FileDiff],
    files_to_change: Sequence[str],
    rules: DiffRules,
    blocked_paths: Sequence[str] = (),
) -> list[str]:
    """Why this patch is not acceptable. An empty list means it passes."""
    if not files:
        return ["the diff is empty: nothing was changed"]
    found: list[str] = []
    if len(files) > rules.max_files:
        found.append(f"{len(files)} files changed, the limit is {rules.max_files}")
    lines = sum(len(f.added) + len(f.removed) for f in files)
    if lines > rules.max_lines:
        found.append(f"{lines} lines changed, the limit is {rules.max_lines}")
    patterns = [*rules.blocked, *blocked_paths]
    for f in files:
        if f.odd_name:
            found.append(f"unusual file name: {f.path}")
            continue
        if is_blocked(f.path, patterns):
            found.append(f"blocked path: {f.path}")
        if not is_allowed(f.path, files_to_change):
            found.append(f"not one of the files to change or its test: {f.path}")
        if f.binary:
            found.append(f"binary file: {f.path}")
        if f.symlink:
            found.append(f"symbolic link: {f.path}")
        if any("�" in line for line in (*f.added, *f.removed)):
            found.append(f"not valid UTF-8: {f.path}")
        if is_test_file(f.path):
            if f.deleted:
                found.append(f"a test file was deleted: {f.path}")
            elif gone := _test_names(f.removed) - _test_names(f.added):
                found.append(f"tests removed from {f.path}: {', '.join(sorted(gone))}")
        if any(SKIPS.search(line) for line in f.added):
            found.append(f"a test skip or focus was added in {f.path}")
    return found

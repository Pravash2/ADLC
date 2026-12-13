"""A git diff, split into files. Expects `git diff --no-renames`."""

import re
from dataclasses import dataclass
from pathlib import PurePosixPath

HEADER = "diff --git "


@dataclass(frozen=True)
class FileDiff:
    path: str
    added: tuple[str, ...]
    removed: tuple[str, ...]
    deleted: bool = False
    binary: bool = False
    symlink: bool = False
    odd_name: bool = False  # quoted by git: control characters, quotes or non-ASCII
    text: str = ""  # this file's part of the patch, exactly


def is_test_file(path: str) -> bool:
    parts = PurePosixPath(path).parts
    name = parts[-1] if parts else ""
    if "tests" in parts[:-1] and name.startswith("test_") and name.endswith(".py"):
        return True
    return "__tests__" in parts[:-1] or bool(re.search(r"\.(test|spec)\.[jt]sx?$", name))


def _one(section: list[str]) -> FileDiff:
    names = section[0][len(HEADER) :]
    odd = '"' in names
    # without renames the line is "a/<path> b/<path>", so the path is half of it
    path = names if odd else names[2 : 2 + (len(names) - 5) // 2]
    added: list[str] = []
    removed: list[str] = []
    deleted = binary = symlink = in_hunk = False
    for line in section[1:]:
        if line.startswith("@@"):
            in_hunk = True
        elif in_hunk:
            if line.startswith("+"):
                added.append(line[1:])
            elif line.startswith("-"):
                removed.append(line[1:])
        else:
            deleted = deleted or line.startswith("deleted file mode")
            binary = binary or line.startswith(("Binary files", "GIT binary patch"))
            symlink = symlink or line.endswith("120000")
    text = "".join(f"{line}\n" for line in section)
    return FileDiff(path, tuple(added), tuple(removed), deleted, binary, symlink, odd, text)


def parse_diff(patch: str) -> list[FileDiff]:
    # split on "\n" only: splitlines() would also cut at form feeds and the like
    lines = patch.removesuffix("\n").split("\n") if patch else []
    starts = [i for i, line in enumerate(lines) if line.startswith(HEADER)]
    ends = [*starts[1:], len(lines)]
    return [_one(lines[a:b]) for a, b in zip(starts, ends, strict=False)]  # empty: no files

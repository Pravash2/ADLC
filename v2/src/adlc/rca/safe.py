"""Small pure helpers for the read-only RCA tools: check a path, parse grep, number lines.

The model chooses every argument of every tool, and what it reads came from outside, so
nothing here trusts its input. No I/O: text in, text out.
"""

from pathlib import PurePosixPath

MAX_HITS = 50  # search_code shows at most this many matches
MAX_LINES = 300  # read_file shows at most this many lines at once
MAX_LINE_CHARS = 200  # a match longer than this is cut (minified code can be one huge line)


def safe_path(path: str) -> str:
    """A repo-relative file or folder name that is safe to hand to git. Raises ValueError
    otherwise. Returned in plain form: 'src//a.ts' and './src/a.ts' both give 'src/a.ts'.

    # TODO(pravash): refuse (raise ValueError) a path that is empty or only spaces; contains a
    #   NUL character, a newline or a backslash; starts with "/" (absolute), "-" (git would
    #   read an option) or ":" (git "magic" pathspec); or has a ".." component ("src/../x").
    #   "a..b" and "..hidden" are fine: only a component that IS ".." is the problem.
    #   — hint: PurePosixPath(path).parts gives the components, and also drops "." and "//".
    #     Imports to add: from pathlib import PurePosixPath
    """
    if not path.strip() or any(c in path for c in "\x00\n\\"):
        raise ValueError(f"bad path: {path!r}")
    if path[0] in "/-:":
        raise ValueError(f"bad path: {path!r}")
    clean = PurePosixPath(path)
    if ".." in clean.parts or not clean.parts:
        raise ValueError(f"bad path: {path!r}")
    return clean.as_posix()


def parse_grep(output: str, sha: str, limit: int = MAX_HITS) -> tuple[list[str], int]:
    """Turn `git grep -n <sha>` output into (the first `limit` hits, how many matched in all).

    git prints '<sha>:<path>:<line>:<text>' per match. A hit becomes '<path>:<line>: <text>'
    with the text stripped and cut to MAX_LINE_CHARS. Lines that are not a match (a '--'
    separator, 'Binary file ...', an empty line) are skipped and not counted.

    # TODO(pravash): write it. Remove the '<sha>:' prefix, then split the rest on ':' at most
    #   twice (a path has no ':' here, but the TEXT often does). Skip a line whose line number
    #   is not digits. Count every valid match, but keep only the first `limit`.
    #   — hint: line.startswith(prefix), line.removeprefix(prefix), rest.split(":", 2)
    """
    prefix = f"{sha}:"
    hits: list[str] = []
    total = 0
    for line in output.split("\n"):
        if not line.startswith(prefix):
            continue
        pieces = line.removeprefix(prefix).split(":", 2)
        if len(pieces) != 3 or not pieces[1].isdigit():
            continue
        total += 1
        if len(hits) < limit:
            path, number, text = pieces
            hits.append(f"{path}:{number}: {text.strip()[:MAX_LINE_CHARS]}")
    return hits, total


def window_lines(text: str, start: int = 1, limit: int = MAX_LINES) -> str:
    """The numbered lines of `text` from line `start`, at most `limit` (never more than
    MAX_LINES, never fewer than 1). Each line is '<number>: <text>'. A '\\r' at a line end is
    dropped, and a final newline does not make an extra empty line.

    If `start` is below 1 it is 1. If `start` is past the last line, return
    'error: the file has N lines'. If lines remain after the window, add a last line
    '... M more lines, call again with start=K' (K is the next line number).

    # TODO(pravash): write it.
    #   — hint: text.split("\\n"), drop the last element if it is "", slice with
    #     lines[start - 1 : end], and number with enumerate(..., start)
    """
    lines = [part.removesuffix("\r") for part in text.split("\n")]
    if lines[-1] == "":
        lines.pop()
    start = max(1, start)
    if start > len(lines):
        return f"error: the file has {len(lines)} lines"
    end = min(len(lines), start - 1 + max(1, min(limit, MAX_LINES)))
    out = [f"{n}: {line}" for n, line in enumerate(lines[start - 1 : end], start)]
    if end < len(lines):
        out.append(f"... {len(lines) - end} more lines, call again with start={end + 1}")
    return "\n".join(out)

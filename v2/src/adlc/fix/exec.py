"""One tool call, run inside the box: `python -m adlc.fix.exec`, the request on stdin.

Used when the agent loop runs on the host (any model but Claude's SDK). The same rules apply as
for the SDK agent, and they are checked here, in the box, where links resolve for real.

Standard library only.
"""

import json
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from adlc.fix.tools import WORKDIR, Catalog, Outcome, path_refusal, run_lint, run_tests

READ_LIMIT = 20_000
MATCH_LIMIT = 60


def target(args: Mapping[str, Any], root: Path) -> Path:
    raw = args.get("path")
    if not isinstance(raw, str) or not raw:
        raise ValueError("give a `path`")
    if reason := path_refusal(raw, root):
        raise ValueError(reason)
    return (root / raw).resolve()


def text_of(args: Mapping[str, Any], name: str) -> str:
    value = args.get(name)
    if not isinstance(value, str):
        raise ValueError(f"give `{name}` as text")
    return value


def read_file(args: Mapping[str, Any], root: Path) -> str:
    content = target(args, root).read_text(errors="replace")
    return content[:READ_LIMIT] + ("\n[cut off]" if len(content) > READ_LIMIT else "")


def search(args: Mapping[str, Any], root: Path) -> str:
    needle = text_of(args, "text")
    found: list[str] = []
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root)
        if ".git" in relative.parts or path.is_symlink() or not path.is_file():
            continue
        for number, line in enumerate(path.read_text(errors="replace").splitlines(), 1):
            if needle in line:
                found.append(f"{relative.as_posix()}:{number}: {line.strip()[:200]}")
                if len(found) == MATCH_LIMIT:
                    return "\n".join([*found, "[more not shown]"])
    return "\n".join(found) or "no match"


def list_files(args: Mapping[str, Any], root: Path) -> str:
    names = sorted(
        p.relative_to(root).as_posix()
        for p in root.rglob("*")
        if p.is_file() and ".git" not in p.relative_to(root).parts
    )
    return "\n".join(names[:500]) or "no files"


def write_file(args: Mapping[str, Any], root: Path) -> str:
    path, content = target(args, root), text_of(args, "content")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content)
    return "written"


def edit_file(args: Mapping[str, Any], root: Path) -> str:
    path, old, new = target(args, root), text_of(args, "old"), text_of(args, "new")
    content = path.read_text()
    if not old or content.count(old) != 1:
        raise ValueError(f"`old` must appear exactly once; it appears {content.count(old)} times")
    path.write_text(content.replace(old, new))
    return "edited"


FILE_ACTIONS = {
    "read_file": read_file,
    "search": search,
    "list_files": list_files,
    "write_file": write_file,
    "edit_file": edit_file,
}


def run_tool(name: str, args: Mapping[str, Any], catalog: Catalog, root: Path) -> Outcome:
    root = root.resolve()
    try:
        if name in FILE_ACTIONS:
            return Outcome(True, FILE_ACTIONS[name](args, root))
        files = args.get("files")
        if name in ("run_tests", "run_lint") and isinstance(files, list):
            runner = run_tests if name == "run_tests" else run_lint
            return runner(files, catalog, root)
        return Outcome(False, f"unknown tool or missing arguments: {name}")
    except (ValueError, OSError) as error:
        return Outcome(False, str(error))


def main() -> None:
    request = json.load(sys.stdin)
    catalog = Catalog(
        tuple(request["test_command"]),
        tuple(request["lint_command"]),
        tuple(request.get("network_tests", ())),
        request.get("toolchain", "python"),
    )
    done = run_tool(request["tool"], request["args"], catalog, WORKDIR)
    print(json.dumps({"ok": done.ok, "text": done.text}))


if __name__ == "__main__":
    main()

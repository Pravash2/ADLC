"""Edit config/adlc.yaml from the dashboard: only listed fields, checked before saving.

ruamel.yaml finds where each value sits in the file; only that text is replaced, so every
comment and line break stays as it was (writing the file back with PyYAML would drop them).
Secrets never pass through here: they live in .env, and the page only says if each is set.
"""

import json
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ValidationError
from ruamel.yaml import YAML

from adlc.core.config import AdlcConfig

Kind = Literal["money", "int", "mode", "names", "command", "text", "bool"]

# Everything the page may change. Anything else (models, prices, labels, sandbox images)
# stays a file edit on purpose: a wrong value there costs money or breaks the sandbox.
GLOBAL_FIELDS: dict[tuple[str, ...], Kind] = {
    ("mode",): "mode",
    ("caps", "run_usd"): "money",
    ("caps", "day_usd"): "money",
    ("approvers",): "names",
    ("gate_timeout_days",): "int",
}
SERVICE_FIELDS: dict[str, Kind] = {
    "target_branch": "text",
    "test_command": "command",
    "lint_command": "command",
    "typecheck_command": "command",
    "blocked_paths": "names",
    "approvers": "names",
    "accept_reports": "bool",
}
MONEY = re.compile(r"^\d{1,6}(\.\d{1,2})?$")


class Change(BaseModel):
    """One edit: where it goes, like ["services", "mobile-app", "target_branch"], and the value."""

    path: list[str]
    value: Any


@dataclass
class Checked:
    diff: list[dict[str, Any]]  # what would change: path, old, new
    problems: list[str]  # empty means it can be saved
    text: str  # the new file, written only when problems is empty


def yaml_rt() -> YAML:
    rt = YAML()  # round trip: it also records the line and column of every key and value
    rt.preserve_quotes = True
    return rt


def kind_of(path: list[str], services: set[str]) -> Kind | None:
    """Which kind of value this path takes, or None when the page may not change it."""
    if len(path) == 3 and path[0] == "services" and path[1] in services:
        return SERVICE_FIELDS.get(path[2])
    return GLOBAL_FIELDS.get(tuple(path))


def clean(kind: Kind, value: Any) -> tuple[Any, str | None]:
    """The value as plain JSON, or a problem in plain words."""
    match kind:
        case "money":
            text = str(value).strip()
            return (text, None) if MONEY.match(text) else (None, "must be an amount like 2.05")
        case "int":
            if isinstance(value, bool) or not str(value).strip().isdigit():
                return None, "must be a whole number"
            return int(value), None
        case "mode":
            return (value, None) if value in ("full", "rca_only") else (None, "unknown mode")
        case "bool":
            return (value, None) if isinstance(value, bool) else (None, "must be on or off")
        case "text":
            text = str(value).strip()
            return (text, None) if text else (None, "cannot be empty")
        case "names" | "command":
            if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
                return None, "must be a list of words"
            items = [v.strip() for v in value if v.strip()]
            if kind == "command" and not items:
                return None, "needs at least the program to run"
            return items, None


def render(value: Any) -> str:
    """A value as YAML text. JSON is valid YAML, and quoting money keeps it an exact decimal."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    return json.dumps(value)


def plain(value: Any) -> Any:
    """ruamel's wrappers as plain JSON values, for the diff and the page."""
    if isinstance(value, list):
        return [str(v) for v in value]
    if isinstance(value, bool | int):
        return value
    return None if value is None else str(value)


def value_end(lines: list[str], line: int, col: int) -> tuple[int, int]:
    """Where a value that starts at (line, col) ends: past its ] or before a # comment."""
    if lines[line][col] != "[":
        text = lines[line]
        comment = text.find(" #", col)
        end = len(text.rstrip("\n")) if comment < 0 else comment
        return line, len(text[:end].rstrip())
    depth, quote = 0, ""
    for n in range(line, len(lines)):
        for i in range(col if n == line else 0, len(lines[n])):
            char = lines[n][i]
            if quote:
                quote = "" if char == quote else quote
            elif char in "\"'":
                quote = char
            elif char == "[":
                depth += 1
            elif char == "]":
                depth -= 1
                if depth == 0:
                    return n, i + 1
    raise ValueError("a list in adlc.yaml is not closed")


def check(path: Path, changes: list[Change]) -> Checked:
    """Apply the changes to a copy of the text and validate the whole config. Writes nothing.

    Only the changed values are rewritten, in place: every other byte of the file, comments
    and line breaks included, stays as it was.
    """
    original = path.read_text(encoding="utf-8")
    doc = yaml_rt().load(original)
    services = set(doc.get("services") or {})
    lines = original.splitlines(keepends=True)
    diff: list[dict[str, Any]] = []
    problems: list[str] = []
    edits: list[tuple[int, int, int, int, str]] = []  # start line, col, end line, col, text
    for change in changes:
        where = ".".join(change.path)
        kind = kind_of(change.path, services)
        if kind is None:
            problems.append(f"{where} cannot be changed from the dashboard")
            continue
        value, problem = clean(kind, change.value)
        if problem:
            problems.append(f"{where} {problem}")
            continue
        parent = doc
        for key in change.path[:-1]:
            parent = parent[key]
        key = change.path[-1]
        old = plain(parent.get(key))
        if old == value:
            continue
        diff.append({"path": change.path, "old": old, "new": value})
        if key in parent:
            line, col = parent.lc.value(key)
            if kind in ("names", "command") and lines[line][col] != "[":
                problems.append(f"{where} is a block list in the file: edit it there")
                continue
            edits.append((line, col, *value_end(lines, line, col), render(value)))
        else:  # a new key: one line after the block's last key, at the same indent
            last = list(parent)[-1]
            k_line, k_col = parent.lc.key(last)
            v_line, v_col = parent.lc.value(last)
            end_line, _ = value_end(lines, v_line, v_col)
            text = " " * k_col + f"{key}: {render(value)}\n"
            edits.append((end_line + 1, 0, end_line + 1, 0, text))
    for s_line, s_col, e_line, e_col, text in sorted(edits, reverse=True):  # bottom up
        head = "".join(lines[:s_line]) + (lines[s_line][:s_col] if s_line < len(lines) else "")
        tail = (lines[e_line][e_col:] if e_line < len(lines) else "") + "".join(lines[e_line + 1 :])
        lines = (head + text + tail).splitlines(keepends=True)
    new_text = "".join(lines)
    if not problems:
        try:  # the same rules as loading the file
            AdlcConfig.model_validate(yaml.safe_load(new_text))
        except ValidationError as error:
            problems += [f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in error.errors()]
    return Checked(diff, problems, new_text)


def save(path: Path, checked: Checked) -> None:
    """Replace the file in one step, so a crash never leaves half a config."""
    if checked.problems:
        raise ValueError("; ".join(checked.problems))
    temp = path.with_suffix(".yaml.saving")
    temp.write_text(checked.text, encoding="utf-8")
    os.replace(temp, path)


def view(config: AdlcConfig) -> dict[str, Any]:
    """The editable values, as the page shows them."""
    return {
        "global": {
            "mode": config.mode,
            "run_usd": str(config.caps.run_usd),
            "day_usd": str(config.caps.day_usd),
            "approvers": config.approvers,
            "gate_timeout_days": config.gate_timeout_days,
        },
        "services": {
            name: {
                "repo": s.repo,
                "target_branch": s.target_branch,
                "test_command": s.test_command,
                "lint_command": s.lint_command,
                "typecheck_command": s.typecheck_command,
                "blocked_paths": s.blocked_paths,
                "approvers": s.approvers,
                "accept_reports": s.accept_reports,
            }
            for name, s in config.services.items()
        },
    }


# ---- a new project (phase E): one more block under `services:` ----

NAME = re.compile(r"^[a-z0-9][a-z0-9-]{1,40}$")
REPO = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
DEFAULTS: dict[str, dict[str, list[str]]] = {  # what most repos of each kind run
    "python": {
        "test_command": ["pytest", "-q"],
        "lint_command": ["ruff", "check", "."],
        "typecheck_command": ["mypy", "."],
    },
    "node": {
        "test_command": ["/node_modules/.bin/jest", "--ci", "--runInBand"],
        "lint_command": ["/node_modules/.bin/eslint", "--quiet", "."],
        "typecheck_command": ["/node_modules/.bin/tsc", "--noEmit"],
    },
}


class NewProject(BaseModel):
    """What the Add project wizard asks. Commands may be left empty: then the defaults apply."""

    name: str
    repo: str
    repo_path: str
    language: Literal["python", "node"]
    target_branch: str = "main"
    error_kind: Literal["sentry", "elastic"]
    error_project: str
    sandbox_image: str = ""  # node only: the sha256 from scripts/build_node_sandbox.sh
    test_command: list[str] = []
    lint_command: list[str] = []
    typecheck_command: list[str] = []
    approvers: list[str] = []
    accept_reports: bool = False
    # skill names from the repo scan to save under skills/<name>/; None: all it drafted
    skills: list[str] | None = None


def project_block(p: NewProject) -> dict[str, Any]:
    """The new service as the values that go in the file, in the file's usual order."""
    commands = DEFAULTS[p.language]
    block: dict[str, Any] = {
        "repo": p.repo.strip(),
        "repo_path": p.repo_path.strip(),
        "target_branch": p.target_branch.strip(),
        "release_tag_pattern": "v*",
        "error_source": {"kind": p.error_kind, "project": p.error_project.strip()},
    }
    if p.accept_reports:
        block["accept_reports"] = True
    if p.language == "node":
        block["toolchain"] = "node"
        block["sandbox_image"] = p.sandbox_image.strip()
    for key in ("test_command", "lint_command", "typecheck_command"):
        given = [part.strip() for part in getattr(p, key) if part.strip()]
        block[key] = given or commands[key]
    block["blocked_paths"] = []
    block["approvers"] = [a.strip() for a in p.approvers if a.strip()]
    return block


def add_project(path: Path, p: NewProject) -> Checked:
    """Append the project to `services:` and validate the whole file. Writes nothing."""
    original = path.read_text(encoding="utf-8")
    doc = yaml_rt().load(original)
    services: Any = doc.get("services") or {}  # ruamel's map: it knows where each key sits
    problems: list[str] = []
    name = p.name.strip()
    if not NAME.match(name):
        problems.append("name: use 2 to 41 lowercase letters, digits or dashes, like mobile-app")
    elif name in services:
        problems.append(f"name: there is already a project called {name}")
    if not REPO.match(p.repo.strip()):
        problems.append("repo: write it as owner/name, like your-org/your-mobile-app")
    if not p.repo_path.strip():
        problems.append("repo_path: where your local clone is, like ~/work/my-repo")
    elif not Path(p.repo_path.strip()).expanduser().is_dir():
        problems.append(f"repo_path: there is no folder at {p.repo_path.strip()}")
    if not p.error_project.strip():
        problems.append("error_project: the project name in Sentry or Elasticsearch")
    if p.language == "node" and not p.sandbox_image.strip():
        problems.append(
            "sandbox_image: a node repo needs its own image; run "
            "scripts/build_node_sandbox.sh <clone> <name> and paste the sha256 it prints"
        )
    block = project_block(p)
    if problems:
        return Checked([], problems, original)
    lines = original.splitlines(keepends=True)
    if not services:
        return Checked([], ["services: the file has no services block to add to"], original)
    last = list(services)[-1]
    inner = services[last]
    last_key = list(inner)[-1]
    _, k_col = services.lc.key(last)
    v_line, v_col = inner.lc.value(last_key)
    end_line, _ = value_end(lines, v_line, v_col)
    pad = " " * k_col
    text = f"{pad}{name}:\n" + "".join(
        f"{pad}  {key}: {render_flow(value)}\n" for key, value in block.items()
    )
    lines.insert(end_line + 1, text)
    new_text = "".join(lines)
    try:
        AdlcConfig.model_validate(yaml.safe_load(new_text))
    except ValidationError as error:
        problems += [f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in error.errors()]
    return Checked([{"path": ["services", name], "old": None, "new": block}], problems, new_text)


def render_flow(value: Any) -> str:
    """Like render, but a small mapping becomes a one-line {key: value} map."""
    if isinstance(value, dict):
        return "{" + ", ".join(f"{k}: {render(v)}" for k, v in value.items()) + "}"
    return render(value)

"""Read a repo and draft its skills and its target branch. Reads files only: no network, no writes.

Each standard skill is drafted only when the repo shows what it is about:

    branching-and-release   CI workflows that run on branch names (ota/*, release/*)
    ota-safe-changes        an OTA workflow, an OTA check script or an OTA package
    testing                 the test framework, where tests live, mocks and setup files
    code-style              lint, format and type-check config and the commands
    project-structure       the folders under src/ (or the package folder)
    i18n                    translation files in more than one language
    data-and-backend        the data or API client the app uses
    do-not-touch            native folders, patches, env files and generated code

Notes the repo already keeps for people or AI tools (CLAUDE.md, AGENTS.md, CONTRIBUTING.md,
.claude/skills) become a `repo-notes-*` skill each, so the agent reads them too.
"""

from __future__ import annotations

import json
import re
import subprocess
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from adlc.skills.files import AUTO, Skill

SKIP_DIRS = {"node_modules", ".git", "Pods", "build", "dist", ".venv", "venv", "__pycache__",
             ".next", "coverage", "vendor", ".gradle"}  # fmt: skip
VERSION = re.compile(r"^(?P<kind>[a-z]+)/(?P<v>\d+\.\d+\.\d+)$")
NOTES_CAP = 1500  # a repo's own notes can be long; the agent gets the start
OTA_PACKAGES = ("react-native-code-push", "@revopush/react-native-code-push", "expo-updates",
                "@hot-updater/react-native")  # fmt: skip
DATA_PACKAGES = {
    "@react-native-firebase/firestore": "Firestore (React Native Firebase)",
    "firebase": "Firebase JS SDK",
    "@supabase/supabase-js": "Supabase",
    "axios": "axios HTTP client",
    "@apollo/client": "Apollo GraphQL",
    "@tanstack/react-query": "React Query",
    "sqlalchemy": "SQLAlchemy",
    "django": "Django ORM",
    "httpx": "httpx HTTP client",
    "requests": "requests HTTP client",
}


@dataclass
class Branch:
    """The branch fixes should target, and why."""

    name: str
    reason: str


@dataclass
class Scan:
    """What the scan found: the branch to target and the skills to write."""

    target_branch: Branch
    skills: list[Skill] = field(default_factory=list)

    def as_json(self) -> dict[str, Any]:
        return {
            "target_branch": self.target_branch.name,
            "branch_reason": self.target_branch.reason,
            "skills": [
                {
                    "name": s.name,
                    "applies_to": s.applies_to,
                    "detected_from": s.detected_from,
                    "body": s.body,
                }
                for s in self.skills
            ],
        }


# ---------------------------------------------------------------- reading the repo


def files_under(root: Path, limit: int = 20000) -> list[str]:
    """Repo-relative paths of the files, skipping dependency and build folders."""
    found: list[str] = []
    stack = [root]
    while stack and len(found) < limit:
        folder = stack.pop()
        try:
            entries = sorted(folder.iterdir())
        except OSError:
            continue
        for entry in entries:
            if entry.is_dir():
                if entry.name not in SKIP_DIRS and not entry.is_symlink():
                    stack.append(entry)
            elif entry.is_file():
                found.append(entry.relative_to(root).as_posix())
    return found


def read(root: Path, name: str) -> str:
    try:
        return (root / name).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return ""


def package_json(root: Path) -> dict[str, Any]:
    try:
        data = json.loads(read(root, "package.json") or "{}")
    except json.JSONDecodeError:
        return {}
    return data if isinstance(data, dict) else {}


def dependencies(pkg: dict[str, Any], root: Path) -> dict[str, str]:
    """Runtime and dev dependencies, by name. Python: names from pyproject or requirements."""
    deps: dict[str, str] = {}
    for key in ("dependencies", "devDependencies"):
        if isinstance(pkg.get(key), dict):
            deps.update({k: str(v) for k, v in pkg[key].items()})
    text = read(root, "pyproject.toml") + "\n" + read(root, "requirements.txt")
    for match in re.finditer(r"""^\s*["']?([A-Za-z0-9_.\-]+)""", text, re.M):
        name = match.group(1).lower()
        if name in DATA_PACKAGES or name in {"pytest", "ruff", "mypy", "black"}:
            deps.setdefault(name, "")
    return deps


def workflow_branches(root: Path) -> list[tuple[str, str, list[str]]]:
    """(file, workflow name, push branch patterns) for each CI workflow that has them."""
    out = []
    folder = root / ".github" / "workflows"
    for path in sorted(folder.glob("*.y*ml")) if folder.is_dir() else []:
        try:
            doc: Any = yaml.safe_load(path.read_text(encoding="utf-8"))
        except (yaml.YAMLError, OSError, UnicodeDecodeError):
            continue
        if not isinstance(doc, dict):
            continue
        on = doc.get("on", doc.get(True))  # YAML 1.1 reads a bare `on:` as True
        push = on.get("push") if isinstance(on, dict) else None
        branches = push.get("branches") if isinstance(push, dict) else None
        if isinstance(branches, list) and branches:
            name = str(doc.get("name") or path.stem)
            out.append((f".github/workflows/{path.name}", name, [str(b) for b in branches]))
    return out


def remote_branches(root: Path) -> list[str]:
    """Branch names on origin as this clone last saw them (run `git fetch` first for fresh ones)."""
    try:
        done = subprocess.run(
            ["git", "-C", str(root), "for-each-ref", "--format=%(refname:short)",
             "refs/remotes/origin"],
            capture_output=True, text=True, timeout=20, check=False,
        )  # fmt: skip
    except (OSError, subprocess.TimeoutExpired):
        return []
    names = [line.removeprefix("origin/") for line in done.stdout.split()]
    return [n for n in names if n and n not in ("HEAD", "origin")]


def default_branch(root: Path, branches: list[str]) -> str:
    try:
        done = subprocess.run(
            ["git", "-C", str(root), "symbolic-ref", "--short", "refs/remotes/origin/HEAD"],
            capture_output=True, text=True, timeout=20, check=False,
        )  # fmt: skip
        if done.returncode == 0 and done.stdout.strip():
            return done.stdout.strip().removeprefix("origin/")
    except (OSError, subprocess.TimeoutExpired):
        pass
    for name in ("main", "master", "develop"):
        if name in branches:
            return name
    return "main"


def newest(branches: list[str], kind: str) -> str | None:
    """The highest kind/X.Y.Z branch, like ota/1.0.6."""
    versions = []
    for name in branches:
        m = VERSION.match(name)
        if m and m.group("kind") == kind:
            versions.append((tuple(int(p) for p in m.group("v").split(".")), name))
    return max(versions)[1] if versions else None


def choose_branch(root: Path, workflows: list[tuple[str, str, list[str]]]) -> Branch:
    """OTA branch if CI publishes from ota/*, else the newest release/*, else the default."""
    branches = remote_branches(root)
    patterns = [p for _, _, ps in workflows for p in ps]
    for kind, why in (("ota", "CI publishes an over-the-air update from ota/X.Y.Z"),
                      ("release", "CI builds the store release from release/X.Y.Z")):  # fmt: skip
        if any(p.startswith(f"{kind}/") for p in patterns):
            found = newest(branches, kind)
            if found:
                return Branch(found, f"{why}; {found} is the newest")
            missing = f"{why}, but this clone sees no {kind}/X.Y.Z branch yet (git fetch?)"
            return Branch(default_branch(root, branches), missing)
    base = default_branch(root, branches)
    return Branch(base, "the repo's default branch: no versioned branches in CI")


# ---------------------------------------------------------------- the standard skills


def skill(name: str, applies_to: list[str], found: list[str], body: str) -> Skill:
    return Skill(name=name, body=body.strip(), applies_to=applies_to, detected_from=found,
                 generated=AUTO)  # fmt: skip


def branching(workflows: list[tuple[str, str, list[str]]], target: Branch) -> Skill | None:
    if not workflows:
        return None
    rows = "\n".join(f"  - `{', '.join(ps)}`: {name} (`{file}`)" for file, name, ps in workflows)
    return skill(
        "branching-and-release",
        ["**"],
        [f for f, _, _ in workflows],
        f"""
# Skill: Branches and what a merge publishes

## Why it matters
A push to these branches starts a build or a publish, so a fix that lands on the wrong branch
ships the wrong thing or nothing at all.

## Rule
- Fixes are based on and go into `{target.name}` ({target.reason}).
- What runs on a push:
{rows}
- Never push to these branches directly: open a PR into `{target.name}` and let a person merge.

## Check
The PR's base branch is `{target.name}`.
""",
    )


def ota_safe(root: Path, files: list[str], deps: dict[str, str],
             workflows: list[tuple[str, str, list[str]]]) -> Skill | None:  # fmt: skip
    found = [f for f, _, ps in workflows if any(p.startswith("ota/") for p in ps)]
    found += [f for f in files if re.search(r"(^|/)check-ota-safe\.[jt]s$", f)]
    found += [f"package.json: {p}" for p in OTA_PACKAGES if p in deps]
    if not found:
        return None
    native = [d for d in ("ios", "android", "patches") if (root / d).is_dir()]
    native_list = ", ".join(f"`{d}/`" for d in native) or "native folders"
    return skill(
        "ota-safe-changes",
        ["**"],
        found,
        f"""
# Skill: Changes that can ship over the air

## Why it matters
Small fixes ship as an OTA update of the JavaScript bundle. An update that needs native code
would crash the installed app.

## Rule
- Keep the fix to JavaScript, TypeScript, styles and assets.
- Do not change {native_list}, or add, remove or upgrade a runtime package in `package.json`:
  those need a store build.
- If the root cause is native, stop and say so in the analysis. Do not work around it in JS.

## Check
The diff touches no native folder and no runtime dependency.
""",
    )


def testing(
    root: Path, files: list[str], pkg: dict[str, Any], deps: dict[str, str]
) -> Skill | None:
    tests = [f for f in files if re.search(r"(\.(test|spec)\.[jt]sx?$)|(^|/)test_[^/]+\.py$", f)]
    if not tests:
        return None
    found: list[str] = []
    rules: list[str] = []
    if (
        "jest" in deps
        or isinstance(pkg.get("jest"), dict)
        or any(f.startswith("jest.config.") for f in files)
    ):
        config = next((f for f in files if f.startswith("jest.config.")), "package.json (jest)")
        found.append(config)
        text = (
            read(root, config) if config.startswith("jest.config.") else json.dumps(pkg.get("jest"))
        )
        preset = re.search(r"""preset["']?\s*[:=]\s*["']([^"']+)""", text)
        rules.append(f"Tests run with Jest{f' (preset `{preset.group(1)}`)' if preset else ''}.")
        setup = re.findall(r"""setupFiles(?:AfterEach)?["']?\s*[:=]\s*\[([^\]]*)\]""", text)
        if setup:
            rules.append(f"Setup files: {', '.join(s.strip() for s in setup if s.strip())}.")
        sample = [read(root, t) for t in tests[:40]]
        globals_import = sum("@jest/globals" in s for s in sample)
        if globals_import:
            rules.append(
                "Import `describe`, `it`, `expect` and `jest` from `@jest/globals`, as the "
                "existing tests do: the type check has no global Jest types."
            )
    if "pytest" in deps or any(f.endswith("conftest.py") for f in files):
        found.append("pytest")
        rules.append("Tests run with pytest; shared fixtures live in `conftest.py`.")
    mocks = sorted({f.split("__mocks__")[0] + "__mocks__/" for f in files if "__mocks__/" in f})
    if mocks:
        found += mocks[:3]
        rules.append(f"Module mocks live in {', '.join(f'`{m}`' for m in mocks[:3])}: reuse them.")
    places = Counter(t.rsplit("/", 1)[0] if "/" in t else "." for t in tests).most_common(3)
    rules.append("Tests live in " + ", ".join(f"`{p}/` ({n})" for p, n in places) + ".")
    names = Counter(re.sub(r"^.*(\.(test|spec)\.[jt]sx?|\.py)$", r"\1", t) for t in tests)
    rules.append(f"Name new tests like the others: `*{names.most_common(1)[0][0]}`.")
    return skill(
        "testing",
        ["**"],
        found or tests[:2],
        "# Skill: How tests are written here\n\n## Rule\n"
        + "\n".join(f"- {r}" for r in rules)
        + "\n\n## Check\nThe new test fails without the fix and passes with it, and the whole "
        "suite still passes.",
    )


def code_style(root: Path, files: list[str], pkg: dict[str, Any]) -> Skill | None:
    found: list[str] = []
    rules: list[str] = []
    top = [f for f in files if "/" not in f]
    lint = next((f for f in top if f.startswith((".eslintrc", "eslint.config"))), None)
    if lint:
        found.append(lint)
        rules.append(f"ESLint config: `{lint}`. Fix new warnings; do not disable rules inline.")
    prettier = next((f for f in top if f.startswith((".prettierrc", "prettier.config"))), None)
    if prettier:
        found.append(prettier)
        text = read(root, prettier).strip()
        shown = f": `{' '.join(text.split())}`" if text and len(text) < 300 else ""
        rules.append(f"Format with Prettier{shown}.")
    if "tsconfig.json" in top:
        found.append("tsconfig.json")
        strict = '"strict": true' in read(root, "tsconfig.json").replace("'", '"')
        rules.append(
            "TypeScript" + (" in strict mode" if strict else "") + ": no `any` to silence it."
        )
    if "pyproject.toml" in top and "[tool.ruff" in read(root, "pyproject.toml"):
        found.append("pyproject.toml")
        rules.append("Python style is ruff's, from pyproject.toml.")
    scripts = pkg.get("scripts") if isinstance(pkg.get("scripts"), dict) else {}
    useful = {
        k: v
        for k, v in (scripts or {}).items()
        if k in ("lint", "test", "typecheck", "tsc", "format")
    }
    if useful:
        rules.append(
            "Commands: " + "; ".join(f"`npm run {k}` ({v})" for k, v in useful.items()) + "."
        )
    if not rules:
        return None
    return skill(
        "code-style",
        ["**"],
        found,
        "# Skill: Code style\n\n## Rule\n"
        + "\n".join(f"- {r}" for r in rules)
        + "\n\n## Check\nLint, format and type check pass with no new warnings.",
    )


def structure(root: Path, files: list[str]) -> Skill | None:
    base = "src" if (root / "src").is_dir() else None
    if base is None:
        packages = [d.name for d in root.iterdir()
                    if d.is_dir() and (d / "__init__.py").exists()]  # fmt: skip
        base = packages[0] if packages else None
    if base is None:
        return None
    counts: Counter[str] = Counter()
    for f in files:
        parts = f.split("/")
        if parts[0] == base and len(parts) > 2:
            counts[parts[1]] += 1
    if not counts:
        return None
    rows = "\n".join(
        f"- `{base}/{d}/` ({n} file{'s' if n != 1 else ''})" for d, n in sorted(counts.items())
    )
    return skill(
        "project-structure",
        [f"{base}/**"],
        [f"{base}/"],
        f"""
# Skill: Where code goes

## Rule
Put new code next to the code it belongs with, in the existing folders:
{rows}

Add a small helper in the same feature folder rather than a new top-level folder.

## Check
No new top-level folder under `{base}/`.
""",
    )


def i18n(files: list[str], deps: dict[str, str]) -> Skill | None:
    locale = re.compile(
        r"(^|/)(locales?|i18n|translations?)/([a-z]{2}(?:[-_][A-Za-z]{2})?)(\.json|/)"
    )
    langs: dict[str, set[str]] = {}
    for f in files:
        m = locale.search(f)
        if m:
            langs.setdefault(f[: m.end(2)], set()).add(m.group(3))
    folder, codes = max(langs.items(), key=lambda kv: len(kv[1]), default=("", set()))
    if len(codes) < 2:
        return None
    lib = "i18next" if "i18next" in deps or "react-i18next" in deps else "the translation helper"
    return skill(
        "i18n",
        ["**/*.tsx", "**/*.jsx", f"{folder}/**"],
        [f"{folder}/"],
        f"""
# Skill: Text on screen is translated

## Rule
- Never put user-facing text straight in a component: use {lib} with a key.
- A new key goes into every language in `{folder}/` ({", ".join(sorted(codes))}), not only English.
- Reuse an existing key when the words are the same.

## Check
Every key used in the change exists in all {len(codes)} languages.
""",
    )


def data_backend(files: list[str], deps: dict[str, str]) -> Skill | None:
    used = [label for name, label in DATA_PACKAGES.items() if name in deps]
    services = sorted({f.rsplit("/", 1)[0] for f in files
                       if re.search(r"(^|/)(services|api)/[^/]+\.[jt]sx?$", f)})  # fmt: skip
    if not used and not services:
        return None
    where = ", ".join(f"`{s}/`" for s in services[:3]) or "the existing data module"
    return skill(
        "data-and-backend",
        [f"{s}/**" for s in services[:3]] or ["**"],
        [f"package.json: {u}" for u in used] + [f"{s}/" for s in services[:3]],
        f"""
# Skill: Data and backend calls

## Rule
- Data comes through {where}{f" ({', '.join(used)})" if used else ""}. Add to those functions
  rather than calling the backend from a screen.
- A fix never changes data or the database schema: missing or wrong data is a data bug for a
  person, not a code change.
- Handle a failed or offline call with the existing error message; never show a URL, host or
  path to the user.

## Check
Tests mock the data layer: no test reaches the real backend.
""",
    )


def do_not_touch(root: Path, files: list[str]) -> Skill | None:
    keep: list[str] = []
    for d in ("ios", "android", "patches", "migrations", "alembic"):
        if (root / d).is_dir():
            keep.append(f"`{d}/`")
    if any(f.startswith(".env") for f in files if "/" not in f):
        keep.append("`.env*` files (secrets)")
    generated = sorted(
        {f for f in files if re.search(r"(__generated__|\.generated\.|_pb2\.py$)", f)}
    )
    if generated:
        keep.append("generated files (" + ", ".join(f"`{g}`" for g in generated[:2]) + ")")
    locks = [f for f in ("package-lock.json", "yarn.lock", "uv.lock", "poetry.lock") if f in files]
    if locks:
        keep.append(", ".join(f"`{f}`" for f in locks) + " (only change with a dependency change)")
    if not keep:
        return None
    return skill(
        "do-not-touch",
        ["**"],
        [k.split("`")[1] for k in keep if "`" in k],
        "# Skill: Files a fix must not change\n\n## Rule\n"
        + "\n".join(f"- {k}" for k in keep)
        + "\n\nIf the cause is in one of these, stop and say so in the analysis.\n\n## Check\n"
        "The diff touches none of them.",
    )


def repo_notes(root: Path, files: list[str]) -> list[Skill]:
    """The repo's own notes for people and AI tools, as skills."""
    notes = ("CLAUDE.md", "AGENTS.md", ".cursorrules", "CONTRIBUTING.md")
    picked: list[str] = [f for f in notes if f in files]
    picked += sorted(f for f in files if re.match(r"\.claude/skills/[^/]+/SKILL\.md$", f))
    out = []
    for f in picked:
        text = read(root, f).strip()
        if not text:
            continue
        slug = re.sub(r"[^a-z0-9]+", "-", f.lower().removesuffix(".md")).strip("-")
        cut = text[:NOTES_CAP] + (
            "\n\n(cut: read the file for the rest)" if len(text) > NOTES_CAP else ""
        )
        out.append(skill(f"repo-notes-{slug}", ["**"], [f], f"# From the repo: `{f}`\n\n{cut}"))
    return out


def scan(root: Path) -> Scan:
    """Draft a repo's skills and its target branch from what is in the clone."""
    root = root.expanduser()
    files = files_under(root)
    pkg = package_json(root)
    deps = dependencies(pkg, root)
    workflows = workflow_branches(root)
    target = choose_branch(root, workflows)
    drafts = [
        branching(workflows, target),
        ota_safe(root, files, deps, workflows),
        testing(root, files, pkg, deps),
        code_style(root, files, pkg),
        structure(root, files),
        i18n(files, deps),
        data_backend(files, deps),
        do_not_touch(root, files),
    ]
    skills = [s for s in drafts if s is not None] + repo_notes(root, files)
    return Scan(target, skills)

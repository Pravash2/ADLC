"""Skill files: Markdown the fix agent reads, one folder per service (`skills/<service>/*.md`).

A file may start with a small header between `---` lines:

    ---
    name: ota-safe-changes
    applies_to: ["src/**"]
    detected_from: [".github/workflows/ota.yml"]
    generated: auto
    ---
    # Skill: ...

`applies_to` limits the skill to fixes that touch those paths. `generated: auto` marks a file the
repo scan wrote, with a checksum of its body; a re-scan replaces it only while the body still
matches. A changed body, `generated: edited` or no header at all means a person wrote or changed
it, and it is never overwritten.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import UTC, datetime
from fnmatch import fnmatchcase
from pathlib import Path
from typing import Any

import yaml

MAX_SKILLS_TEXT = 6000  # what the fix agent is shown; the rest of the brief has its own cap
AUTO = "auto"


@dataclass
class Skill:
    """One skill: its header values and its Markdown body (without the header)."""

    name: str
    body: str
    applies_to: list[str] = field(default_factory=lambda: ["**"])
    detected_from: list[str] = field(default_factory=list)
    generated: str = "edited"
    checksum: str = ""  # of the body as the scan wrote it; set for `auto` files

    @property
    def edited(self) -> bool:
        """A person wrote or changed it: not `auto`, or the body no longer matches the scan."""
        return self.generated != AUTO or (
            bool(self.checksum) and self.checksum != digest(self.body)
        )

    def text(self) -> str:
        """The whole file: header, then body."""
        header = {
            "name": self.name,
            "applies_to": self.applies_to,
            "detected_from": self.detected_from,
            "generated": self.generated,
        }
        if self.generated == AUTO:
            header["checksum"] = digest(self.body)
        # default_flow_style=None: the lists stay on one line, like ["src/**"]
        head = yaml.safe_dump(header, sort_keys=False, default_flow_style=None, width=1000)
        return "---\n" + head + "---\n" + self.body.strip() + "\n"

    def matches(self, files: list[str] | None) -> bool:
        """Whether the fix touches a path this skill is about. No files known: it applies."""
        if not files:
            return True
        return any(fnmatchcase(f, pattern) or fnmatchcase(f, pattern.removesuffix("/**") + "/*")
                   for f in files for pattern in self.applies_to)  # fmt: skip


def digest(body: str) -> str:
    return hashlib.sha256(body.strip().encode()).hexdigest()[:12]


def parse(name: str, text: str) -> Skill:
    """A file's text as a Skill. A file with no header (or a broken one) applies everywhere."""
    if text.startswith("---\n"):
        end = text.find("\n---\n", 4)
        if end != -1:
            try:
                meta: Any = yaml.safe_load(text[4:end]) or {}
            except yaml.YAMLError:
                meta = None
            if isinstance(meta, dict):
                applies = meta.get("applies_to") or ["**"]
                found = meta.get("detected_from") or []
                return Skill(
                    name=str(meta.get("name") or name),
                    body=text[end + 5 :].strip(),
                    applies_to=[str(p) for p in applies] if isinstance(applies, list) else ["**"],
                    detected_from=[str(p) for p in found] if isinstance(found, list) else [],
                    generated=str(meta.get("generated") or "edited"),
                    checksum=str(meta.get("checksum") or ""),
                )
    return Skill(name=name, body=text.strip())


def load_skills(directory: Path, service: str) -> list[dict[str, Any]]:
    """The markdown files in <directory>/<service>/, by name. A missing folder means none."""
    folder = directory / service
    if not folder.is_dir():
        return []
    found = []
    for path in sorted(folder.glob("*.md")):
        modified = datetime.fromtimestamp(path.stat().st_mtime, UTC)
        skill = parse(path.stem, path.read_text(encoding="utf-8"))
        found.append(
            {
                "file": path.name,
                "body": skill.body,
                "updated": modified.strftime("%Y-%m-%d"),
                "applies_to": skill.applies_to,
                "detected_from": skill.detected_from,
                "generated": "edited" if skill.edited else skill.generated,
            }
        )
    return found


def skills_text(skills: list[dict[str, Any]], files: list[str] | None = None) -> str:
    """The skills for this fix as one block for the agent's brief. Empty if none apply.

    Only skills whose `applies_to` matches one of `files` are used. Whole skills are added
    until the cap, so a skill is never cut in the middle of a rule; people's own skills
    (not `auto`) go first.
    """
    chosen = [
        s for s in skills
        if Skill(s["file"], s["body"], s.get("applies_to") or ["**"]).matches(files)
    ]  # fmt: skip
    chosen.sort(key=lambda s: s.get("generated") == AUTO)  # stable: people's first, then auto
    parts: list[str] = []
    used = 0
    for s in chosen:
        part = f"## {s['file']}\n{s['body'].strip()}"
        if used + len(part) > MAX_SKILLS_TEXT:
            if not parts:  # one huge skill: better its start than nothing
                parts.append(part[:MAX_SKILLS_TEXT])
            continue
        parts.append(part)
        used += len(part) + 2
    return "\n\n".join(parts)


def write_skills(directory: Path, service: str, skills: list[Skill]) -> dict[str, list[str]]:
    """Save scanned skills. A file a person wrote or changed is kept as it is.

    Returns the file names written and the ones kept.
    """
    folder = directory / service
    written: list[str] = []
    kept: list[str] = []
    if skills:
        folder.mkdir(parents=True, exist_ok=True)
    for skill in skills:
        path = folder / f"{skill.name}.md"
        if path.exists() and parse(path.stem, path.read_text(encoding="utf-8")).edited:
            kept.append(path.name)
            continue
        path.write_text(skill.text(), encoding="utf-8")
        written.append(path.name)
    return {"written": written, "kept": kept}

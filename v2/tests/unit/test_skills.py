"""Skills drafted from a repo: the branch it ships from, the rules it shows, and edits kept."""

import json
import subprocess
from pathlib import Path

from adlc.skills.files import AUTO, Skill, load_skills, parse, skills_text, write_skills
from adlc.skills.scan import newest, scan


def make_repo(root: Path) -> Path:
    """A small React Native repo with an OTA workflow, Jest tests and five languages."""
    (root / ".github" / "workflows").mkdir(parents=True)
    (root / ".github" / "workflows" / "ota.yml").write_text(
        "name: OTA to Staging\non:\n  push:\n    branches: ['ota/[0-9]+.[0-9]+.[0-9]+']\n"
    )
    (root / ".github" / "workflows" / "release.yml").write_text(
        "name: Release\non:\n  push:\n    branches: ['release/[0-9]+.[0-9]+.[0-9]+']\n"
    )
    (root / "package.json").write_text(
        json.dumps(
            {
                "scripts": {"lint": "eslint .", "test": "jest"},
                "dependencies": {"@revopush/react-native-code-push": "1", "i18next": "1"},
                "devDependencies": {"jest": "29"},
            }
        )
    )
    (root / "jest.config.js").write_text("module.exports = {preset: 'react-native'};")
    for lang in ("en", "hi", "ta"):
        (root / "src" / "i18n" / "locales").mkdir(parents=True, exist_ok=True)
        (root / "src" / "i18n" / "locales" / f"{lang}.json").write_text("{}")
    (root / "src" / "services").mkdir(parents=True)
    (root / "src" / "services" / "api.ts").write_text("export {};")
    (root / "src" / "__tests__").mkdir()
    (root / "src" / "__tests__" / "api.test.ts").write_text(
        "import {describe, it, expect} from '@jest/globals';"
    )
    (root / "ios").mkdir()
    (root / "CLAUDE.md").write_text("Fixes go into ota/X.Y.Z.")
    return root


def git(root: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)


def test_the_newest_versioned_branch_wins_by_number_not_by_text() -> None:
    names = ["ota/1.0.9", "ota/1.0.10", "release/2.0.0", "main"]
    assert newest(names, "ota") == "ota/1.0.10"
    assert newest(names, "release") == "release/2.0.0"
    assert newest(names, "hotfix") is None


def test_a_repo_that_publishes_from_ota_branches_targets_the_newest_one(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "app")
    git(repo, "init", "-q", "-b", "master")
    git(
        repo,
        "-c",
        "user.email=a@b.c",
        "-c",
        "user.name=a",
        "commit",
        "-q",
        "--allow-empty",
        "-m",
        "x",
    )
    for name in ("release/1.0.6", "ota/1.0.5", "ota/1.0.6"):
        git(repo, "update-ref", f"refs/remotes/origin/{name}", "HEAD")
    found = scan(repo)
    assert found.target_branch.name == "ota/1.0.6"
    names = [s.name for s in found.skills]
    assert names[:2] == ["branching-and-release", "ota-safe-changes"]
    assert {"testing", "code-style", "i18n", "data-and-backend", "do-not-touch"} <= set(names)
    assert "repo-notes-claude" in names
    i18n = next(s for s in found.skills if s.name == "i18n")
    assert "en, hi, ta" in i18n.body and i18n.generated == AUTO
    testing = next(s for s in found.skills if s.name == "testing")
    assert "@jest/globals" in testing.body and "react-native" in testing.body


def test_a_plain_repo_gets_its_default_branch_and_no_invented_skills(tmp_path: Path) -> None:
    (tmp_path / "README.md").write_text("hello")
    found = scan(tmp_path)
    assert found.target_branch.name == "main"
    assert found.skills == []


def test_a_skill_file_round_trips_and_an_old_file_without_a_header_still_loads() -> None:
    made = Skill("i18n", "# Skill\nbody", ["src/**"], ["src/i18n/"], AUTO)
    back = parse("i18n", made.text())
    assert (back.name, back.body, back.applies_to, back.generated) == (
        "i18n", "# Skill\nbody", ["src/**"], AUTO,
    )  # fmt: skip
    old = parse("offline-errors", "# Skill: Offline\n\nrule")
    assert old.applies_to == ["**"] and old.generated == "edited"


def test_only_skills_for_the_files_being_fixed_reach_the_agent(tmp_path: Path) -> None:
    write_skills(tmp_path, "app", [
        Skill("i18n", "translate it", ["src/i18n/**", "**/*.tsx"], [], AUTO),
        Skill("data", "use services", ["src/services/**"], [], AUTO),
    ])  # fmt: skip
    skills = load_skills(tmp_path, "app")
    text = skills_text(skills, ["src/services/api.ts"])
    assert "use services" in text and "translate it" not in text
    assert "translate it" in skills_text(skills, ["src/screens/Home.tsx"])
    assert "translate it" in skills_text(skills)  # no files known: all of them


def test_a_skill_a_person_edited_is_kept_on_a_new_scan(tmp_path: Path) -> None:
    first = write_skills(tmp_path, "app", [Skill("testing", "v1", generated=AUTO)])
    assert first == {"written": ["testing.md"], "kept": []}
    path = tmp_path / "app" / "testing.md"
    path.write_text(path.read_text().replace("generated: auto", "generated: edited") + "mine\n")
    again = write_skills(tmp_path, "app", [Skill("testing", "v2", generated=AUTO)])
    assert again == {"written": [], "kept": ["testing.md"]}
    assert "mine" in path.read_text()


def test_people_s_skills_go_first_and_whole_skills_are_dropped_at_the_cap() -> None:
    skills = [
        {"file": "auto.md", "body": "a" * 4000, "generated": AUTO},
        {"file": "mine.md", "body": "m" * 4000, "generated": "edited"},
    ]
    text = skills_text(skills)
    assert text.startswith("## mine.md") and "auto.md" not in text


def test_editing_the_body_of_a_scanned_skill_is_enough_to_keep_it(tmp_path: Path) -> None:
    write_skills(tmp_path, "app", [Skill("i18n", "v1", generated=AUTO)])
    path = tmp_path / "app" / "i18n.md"
    assert "generated: auto" in path.read_text()  # nobody changed the header
    path.write_text(path.read_text().replace("v1", "v1 plus our own rule"))
    again = write_skills(tmp_path, "app", [Skill("i18n", "v2", generated=AUTO)])
    assert again["kept"] == ["i18n.md"] and "our own rule" in path.read_text()
    untouched = write_skills(tmp_path, "other", [Skill("i18n", "v1", generated=AUTO)])
    assert write_skills(tmp_path, "other", [Skill("i18n", "v2", generated=AUTO)])["written"] == [
        "i18n.md"
    ] and untouched["written"] == ["i18n.md"]

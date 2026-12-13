"""Adding a project from the dashboard: one new block in adlc.yaml, comments kept."""

import shutil
from pathlib import Path

import pytest
import yaml

from adlc.api.settings_edit import NewProject, add_project, save
from adlc.core.config import AdlcConfig

V2 = Path(__file__).parents[2]


@pytest.fixture
def config(tmp_path: Path) -> Path:
    copy = tmp_path / "adlc.yaml"
    shutil.copy(V2 / "config" / "adlc.yaml", copy)
    return copy


def new(tmp_path: Path, **changes: object) -> NewProject:
    values: dict[str, object] = {
        "name": "billing-api",
        "repo": "acme/billing-api",
        "repo_path": str(tmp_path),
        "language": "python",
        "error_kind": "elastic",
        "error_project": "billing",
        "approvers": ["Ada", " "],
    }
    return NewProject.model_validate(values | changes)


def test_a_python_project_gets_the_usual_commands_and_keeps_every_comment(
    config: Path, tmp_path: Path
) -> None:
    before = config.read_text()
    checked = add_project(config, new(tmp_path))
    assert checked.problems == []
    save(config, checked)
    after = config.read_text()
    assert all(line in after for line in before.splitlines())  # nothing lost or reworded
    service = AdlcConfig.model_validate(yaml.safe_load(after)).services["billing-api"]
    assert service.test_command == ["pytest", "-q"] and service.approvers == ["Ada"]
    assert service.error_source.project == "billing" and service.toolchain is None


def test_problems_are_named_in_plain_words(config: Path, tmp_path: Path) -> None:
    checked = add_project(
        config,
        new(tmp_path, name="Mobile App", repo="no-slash", repo_path="/no/such/folder"),
    )
    joined = " ".join(checked.problems)
    assert "lowercase" in joined and "owner/name" in joined and "no folder" in joined
    taken = add_project(config, new(tmp_path, name="mobile-app"))
    assert taken.problems == ["name: there is already a project called mobile-app"]


def test_a_node_project_needs_its_sandbox_image(config: Path, tmp_path: Path) -> None:
    missing = add_project(config, new(tmp_path, language="node"))
    assert any("build_node_sandbox" in p for p in missing.problems)
    image = "sha256:" + "a" * 64
    ok = add_project(config, new(tmp_path, language="node", sandbox_image=image))
    assert ok.problems == []
    service = AdlcConfig.model_validate(yaml.safe_load(ok.text)).services["billing-api"]
    assert service.toolchain == "node" and service.test_command[0].endswith("jest")

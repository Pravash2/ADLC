"""Step 7.3: rules the sandbox image's build files must keep. No Docker needed."""

import re
from pathlib import Path

import pytest
from pydantic import ValidationError

from adlc.core.config import AdlcConfig, load_config

ROOT = Path(__file__).parents[2]
DOCKERFILE = (ROOT / "docker" / "sandbox-fixtures.Dockerfile").read_text()
LOCK = (ROOT / "docker" / "sandbox-requirements.txt").read_text()
CODE = [line for line in DOCKERFILE.splitlines() if line and not line.startswith("#")]


def test_the_base_image_is_pinned_by_digest() -> None:
    [base] = [line for line in CODE if line.startswith("FROM ")]
    assert re.search(r"@sha256:[0-9a-f]{64}$", base), base


def test_it_ends_as_a_normal_user() -> None:
    assert [line for line in CODE if line.startswith("USER ")][-1] == "USER 1000:1000"


def test_packages_are_locked_with_hashes() -> None:
    assert "--require-hashes" in DOCKERFILE
    blocks = re.split(r"\n(?=[a-z0-9])", LOCK)[1:]
    assert len(blocks) > 5
    for block in blocks:
        assert "==" in block and "--hash=sha256:" in block, block.splitlines()[0]
    for name in ("claude-agent-sdk", "pytest", "ruff"):
        assert f"\n{name}==" in LOCK


def test_no_credential_is_built_into_the_image() -> None:
    assert not re.search(r"(?i)api_key|auth_token|secret|password|AWS_", "\n".join(CODE))


def test_the_build_context_is_only_the_docker_folder() -> None:
    script = (ROOT / "scripts" / "build_sandbox.sh").read_text()
    assert re.search(r"-t adlc-sandbox-fixtures docker\n", script)
    assert not [line for line in CODE if line.startswith("ADD ")]


def test_the_config_pins_the_image_by_id_not_by_name() -> None:
    config = load_config()
    assert config.sandbox_image is not None and config.sandbox_image.startswith("sha256:")
    for floating in ("adlc-sandbox-fixtures", "adlc-sandbox-fixtures:latest"):
        with pytest.raises(ValidationError):
            AdlcConfig.model_validate(config.model_dump() | {"sandbox_image": floating})

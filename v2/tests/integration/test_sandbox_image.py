"""Step 7.3: the built image, locked down. Skipped until scripts/build_sandbox.sh has run."""

import shutil
import subprocess
from pathlib import Path

import pytest

from adlc.core.config import load_config

IMAGE = "adlc-sandbox-fixtures"
LOCKED = [
    "--rm", "--pull", "never", "--network", "none", "--read-only",
    "--tmpfs", "/tmp:size=512m", "--tmpfs", "/home/agent:uid=1000,gid=1000,size=500m",
    "--user", "1000:1000", "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
    "--cpus", "2", "--memory", "4g", "--pids-limit", "256",
]  # fmt: skip


def built() -> bool:
    if shutil.which("docker") is None:
        return False
    found = subprocess.run(["docker", "image", "inspect", IMAGE], capture_output=True, timeout=30)
    return found.returncode == 0


pytestmark = pytest.mark.skipif(not built(), reason=f"image {IMAGE} is not built")


def test_the_pinned_id_is_the_image_that_is_built() -> None:
    argv = ["docker", "image", "inspect", "--format", "{{.Id}}", IMAGE]
    done = subprocess.run(argv, capture_output=True, text=True, timeout=30)
    assert done.stdout.strip() == load_config().sandbox_image, "paste the new ID into adlc.yaml"


def box(command: str, *extra: str) -> subprocess.CompletedProcess[str]:
    argv = ["docker", "run", *LOCKED, *extra, IMAGE, "sh", "-c", command]
    return subprocess.run(argv, capture_output=True, text=True, timeout=120)


def test_it_runs_as_user_1000_with_the_tools_installed() -> None:
    done = box("id -u && git --version && rg --version && pytest --version && ruff --version")
    assert done.returncode == 0, done.stderr
    assert done.stdout.splitlines()[0] == "1000"


def test_the_agent_sdk_and_its_binary_work_without_a_network() -> None:
    code = (
        "import claude_agent_sdk, pathlib, subprocess;"
        "folder = pathlib.Path(claude_agent_sdk.__file__).parent / '_bundled';"
        "print(subprocess.run([folder / 'claude', '--version'],"
        " capture_output=True, text=True, check=True).stdout)"
    )
    done = box(f'python -c "{code}"')
    assert done.returncode == 0, done.stderr
    assert "Claude Code" in done.stdout


def test_a_repo_runs_its_tests_inside_the_box(tmp_path: Path) -> None:
    (tmp_path / "app.py").write_text("def double(n: int) -> int:\n    return n * 2\n")
    (tmp_path / "test_app.py").write_text(
        "from app import double\n\n\ndef test_double() -> None:\n    assert double(2) == 4\n"
    )
    done = box("pytest -q -p no:cacheprovider", "-v", f"{tmp_path}:/work:ro")
    assert done.returncode == 0, done.stdout + done.stderr
    assert "1 passed" in done.stdout


def test_there_is_no_internet_and_the_system_is_read_only() -> None:
    reach = "python -c \"import socket; socket.create_connection(('1.1.1.1', 443), 3)\""
    assert box(reach).returncode != 0
    assert box("touch /usr/x").returncode != 0
    assert "ANTHROPIC" not in box("env").stdout

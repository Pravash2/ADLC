"""Step 7.4: how the box is started. No Docker needed."""

import subprocess
from typing import Any

import pytest

from adlc.core.config import load_config
from adlc.sandbox import docker as docker_module
from adlc.sandbox.base import TIMED_OUT, UnknownCommand
from adlc.sandbox.docker import DockerSandbox, docker_run_args, docker_sandbox

IMAGE = "sha256:" + "a" * 64


def args(network: str = "none", wall: int = 1200) -> list[str]:
    return docker_run_args("box-1", "vol-1", IMAGE, network, wall)


def value(flag: str, found: list[str]) -> str:
    assert flag in found, flag
    return found[found.index(flag) + 1]


@pytest.mark.parametrize(
    ("flag", "expected"),
    [
        ("--name", "box-1"),
        ("--label", "adlc=sandbox"),
        ("--pull", "never"),
        ("--network", "none"),
        ("--user", "1000:1000"),
        ("--cap-drop", "ALL"),
        ("--security-opt", "no-new-privileges"),
        ("--cpus", "2"),
        ("--memory", "4g"),
        ("--pids-limit", "256"),
        ("--mount", "type=volume,src=vol-1,dst=/work"),
    ],
)
def test_each_flag_has_its_value(flag: str, expected: str) -> None:
    assert value(flag, args()) == expected


def test_it_starts_detached_with_a_read_only_root() -> None:
    found = args()
    assert found[0] == "run" and "--read-only" in found
    assert "-d" in found or "--detach" in found


def test_the_two_writable_places_are_in_memory() -> None:
    found = args()
    tmpfs = [found[i + 1] for i, item in enumerate(found) if item == "--tmpfs"]
    assert tmpfs == ["/tmp:size=512m", "/home/agent:uid=1000,gid=1000,size=500m"]


def test_the_image_is_followed_by_the_wall_clock_sleep() -> None:
    assert args(wall=90)[-3:] == [IMAGE, "sleep", "90"]


def test_the_network_is_the_one_asked_for() -> None:
    assert value("--network", args("adlc-sandbox")) == "adlc-sandbox"


def test_nothing_of_the_host_is_mounted() -> None:
    joined = " ".join(args())
    for bad in ("-v ", "--volume", "type=bind", "docker.sock", "--privileged", "--env", "-e "):
        assert bad not in joined, bad


@pytest.mark.parametrize("network", ["host", "bridge", "default", ""])
def test_a_network_that_reaches_the_internet_is_refused(
    network: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Any
) -> None:
    def never(*args: str, **kwargs: Any) -> bytes:
        raise AssertionError("docker was called")

    monkeypatch.setattr(docker_module, "docker", never)
    with (
        pytest.raises(ValueError),
        docker_sandbox(tmp_path, "a" * 40, {}, IMAGE, network=network),
    ):
        pass


def sandbox(tmp_path: Any) -> DockerSandbox:
    commands = {"tests": ["pytest", "-q"]}
    return DockerSandbox("box-1", tmp_path, commands, {}, timeout=60)


def test_run_wraps_the_command_in_an_in_box_timeout(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Any
) -> None:
    seen: dict[str, Any] = {}

    def fake(argv: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        seen.update(kwargs, argv=argv)
        return subprocess.CompletedProcess(argv, 1, "boom")

    monkeypatch.setattr(subprocess, "run", fake)
    result = sandbox(tmp_path).run("tests")
    assert (result.exit_code, result.output) == (1, "boom")
    assert seen["argv"] == [
        "docker", "exec", "--workdir", "/work", "box-1",
        "timeout", "-k", "5", "60", "pytest", "-q",
    ]  # fmt: skip
    assert seen["timeout"] > 60 and seen["stderr"] == subprocess.STDOUT
    assert not seen.get("shell")


def test_run_gives_124_if_docker_itself_hangs(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Any
) -> None:
    def hang(argv: list[str], **kwargs: Any) -> None:
        raise subprocess.TimeoutExpired(argv, 75)

    monkeypatch.setattr(subprocess, "run", hang)
    assert sandbox(tmp_path).run("tests").exit_code == TIMED_OUT


def test_run_refuses_a_name_that_is_not_in_the_catalog(tmp_path: Any) -> None:
    with pytest.raises(UnknownCommand):
        sandbox(tmp_path).run("rm -rf /")


def test_the_box_uses_its_own_python() -> None:
    config = load_config()
    assert config.commands("python")["tests"][0] == "python"
    assert config.commands()["tests"][0] != "python"

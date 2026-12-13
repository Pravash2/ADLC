"""The Docker sandbox: the same interface as the local one, but a locked room. (step 7.4)

    host: clone one commit  ->  copy the files into a new volume  ->  run commands in the box
    host: copy the files back out  ->  git diff against OUR clone  ->  remove box and volume

The box never has a .git folder, so nothing done inside it can hide a change from diff().
No host folder and no docker.sock is ever mounted. Docker is used through its CLI.
"""

import io
import shutil
import subprocess
import tarfile
import tempfile
import uuid
from collections.abc import Iterator, Mapping
from contextlib import contextmanager, suppress
from pathlib import Path

from adlc.evidence.git import check_sha
from adlc.sandbox.base import TIMED_OUT, CommandResult, UnknownCommand
from adlc.sandbox.local import box_env, git

WORK = "/work"
LABEL = "adlc=sandbox"  # so leftovers can be found: docker ps -a --filter label=adlc=sandbox
NETWORKS = ("none", "adlc-sandbox")  # never the normal networks, which reach the internet
WALL_SECONDS = 20 * 60
MAX_WORK_BYTES = 500 * 1024 * 1024
OUR_TIMEOUT_MARGIN = 15  # seconds we wait beyond the in-box timeout


class SandboxError(Exception):
    """Docker itself failed: the box could not be made, filled or read."""


class PatchError(SandboxError):
    """The patch we were given does not apply."""


def docker(*args: str, input: bytes | None = None, timeout: float = 120) -> bytes:
    """Run one docker command that must succeed."""
    try:
        done = subprocess.run(
            ["docker", *args], input=input, capture_output=True, timeout=timeout, check=True
        )
    except subprocess.CalledProcessError as error:
        message = error.stderr.decode("utf-8", errors="replace").strip()
        raise SandboxError(f"docker {args[0]} failed: {message[-500:]}") from error
    except (subprocess.TimeoutExpired, FileNotFoundError) as error:
        raise SandboxError(f"docker {args[0]} failed: {error}") from error
    return done.stdout


def clone_at(repo: Path, sha: str, dest: Path, env: Mapping[str, str]) -> None:
    """A shallow clone of exactly one commit of the local `repo` into the empty folder `dest`."""
    check_sha(sha)
    git(dest, env, "init", "-q")
    git(dest, env, "fetch", "-q", "--depth", "1", repo.resolve().as_uri(), sha)
    git(dest, env, "checkout", "-q", "--detach", "FETCH_HEAD")


def apply_patch(clone: Path, file: Path, patch: str, env: Mapping[str, str]) -> None:
    file.write_bytes(patch.encode("utf-8"))
    try:
        git(clone, env, "apply", "--whitespace=nowarn", str(file))
    except subprocess.CalledProcessError as error:
        message = error.stderr.decode("utf-8", errors="replace").strip()
        raise PatchError(f"the patch does not apply: {message[-500:]}") from error


def pack(folder: Path) -> bytes:
    """The files of `folder` as a tar, without .git, owned by the box user."""

    def keep(info: tarfile.TarInfo) -> tarfile.TarInfo | None:
        if ".git" in Path(info.name).parts:
            return None
        info.uid = info.gid = 1000
        info.uname = info.gname = ""
        return info

    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w") as tar:
        for entry in sorted(folder.iterdir()):
            tar.add(entry, arcname=entry.name, filter=keep)
    return out.getvalue()


def unpack(data: bytes, dest: Path) -> None:
    """Extract a tar that came OUT of a box, so it is not trusted. Any .git in it is dropped,
    and the "data" filter refuses paths and links that would land outside `dest`."""

    def keep(info: tarfile.TarInfo, path: str) -> tarfile.TarInfo | None:
        if ".git" in Path(info.name).parts:
            return None
        return tarfile.data_filter(info, path)

    try:
        with tarfile.open(fileobj=io.BytesIO(data), mode="r") as tar:
            tar.extractall(dest, filter=keep)
    except tarfile.TarError as error:
        raise SandboxError(f"unsafe files came out of the box: {error}") from error


def docker_run_args(
    name: str, volume: str, image: str, network: str, wall_seconds: int
) -> list[str]:
    """The arguments for `docker ...` that start one locked-down box in the background.

    Locked down: no host folders, no capabilities, read-only root, limited CPU, memory and
    processes. The box's only command is a sleep, so it stops by itself.
    """
    # fmt: off  (one flag and its value per line is easier to review)
    return [
        "run",
        "--detach",
        "--name",
        name,
        "--label",
        LABEL,
        "--pull",
        "never",
        "--network",
        network,
        "--user",
        "1000:1000",
        "--read-only",
        "--tmpfs",
        "/tmp:size=512m",
        "--tmpfs",
        "/home/agent:uid=1000,gid=1000,size=500m",
        "--cap-drop",
        "ALL",
        "--security-opt",
        "no-new-privileges",
        "--cpus",
        "2",
        "--memory",
        "4g",
        "--pids-limit",
        "256",
        "--mount",
        f"type=volume,src={volume},dst={WORK}",
        image,
        "sleep",
        str(wall_seconds),
    ]
    # fmt: on


class DockerSandbox:
    def __init__(
        self,
        name: str,
        clone: Path,
        commands: Mapping[str, list[str]],
        env: Mapping[str, str],
        timeout: int,
    ) -> None:
        self.name = name
        self._clone = clone  # our own pristine copy, never shown to the box
        self._commands = commands
        self._env = env
        self._timeout = timeout

    @property
    def path(self) -> Path:
        return Path(WORK)  # a path inside the box

    def run(self, name: str) -> CommandResult:
        """Run the catalog command called `name` inside the box.

        The Linux `timeout` program runs in the box, so the limit kills the process there. Our
        own, longer timeout is only a backstop for a hung docker client.
        """
        if name not in self._commands:
            raise UnknownCommand(name)
        in_box = ["timeout", "-k", "5", str(self._timeout), *self._commands[name]]
        argv = ["docker", "exec", "--workdir", WORK, self.name, *in_box]
        try:
            done = subprocess.run(
                argv,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                encoding="utf-8",
                errors="replace",
                timeout=self._timeout + OUR_TIMEOUT_MARGIN,
            )
        except subprocess.TimeoutExpired:
            return CommandResult(TIMED_OUT, f"{name} took more than {self._timeout}s")
        return CommandResult(done.returncode, done.stdout)

    def diff(self) -> str:
        """What changed in the box, compared by us, on the host, with our own clone."""
        size = int(docker("exec", self.name, "du", "-sb", WORK).split()[0])
        if size > MAX_WORK_BYTES:
            raise SandboxError(f"the box holds {size} bytes, more than {MAX_WORK_BYTES}")
        data = docker("exec", self.name, "tar", "-c", "-C", WORK, ".")
        with tempfile.TemporaryDirectory(prefix="adlc-diff-") as folder:
            unpack(data, Path(folder))
            where = (f"--git-dir={self._clone / '.git'}", f"--work-tree={folder}")
            git(self._clone, self._env, *where, "add", "-A")
            return git(
                self._clone,
                self._env,
                *where,
                "diff",
                "--cached",
                "--no-renames",
                "--no-ext-diff",
                "--no-textconv",
                "HEAD",
            )


@contextmanager
def docker_sandbox(
    repo: Path,
    sha: str,
    commands: Mapping[str, list[str]],
    image: str,
    *,
    network: str = "none",
    timeout: int = 600,
    wall_seconds: int = WALL_SECONDS,
    patch: str = "",
) -> Iterator[DockerSandbox]:
    """`with docker_sandbox(repo, sha, commands, image) as box:` - removed afterwards.

    `patch` is a git diff applied to the files before they go in. The box, its volume and our
    temporary folder are removed whatever fails.
    """
    if network not in NETWORKS:
        raise ValueError(f"network {network!r} is not allowed")
    ident = uuid.uuid4().hex[:12]
    name, volume = f"adlc-box-{ident}", f"adlc-work-{ident}"
    root = Path(tempfile.mkdtemp(prefix="adlc-docker-"))
    try:
        clone, home = root / "clone", root / "home"
        clone.mkdir()
        home.mkdir()
        env = box_env(home)
        clone_at(repo, sha, clone, env)
        if patch:
            apply_patch(clone, root / "change.patch", patch, env)
        docker("volume", "create", "--label", LABEL, volume)
        docker(*docker_run_args(name, volume, image, network, wall_seconds))
        docker("exec", "-i", name, "tar", "-x", "-C", WORK, input=pack(clone))
        yield DockerSandbox(name, clone, commands, env, timeout)
    finally:
        with suppress(SandboxError):
            docker("rm", "-f", name)
        with suppress(SandboxError):
            docker("volume", "rm", "-f", volume)
        shutil.rmtree(root, ignore_errors=True)

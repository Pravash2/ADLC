"""Try your sandbox on a real repo: it works on a copy and shows that yours did not change.

Run: uv run python learn/d7_2/real_repo.py ~/work/some-repo ls

WARNING: the local box is a copy, not a locked room. The command runs as you, with your
network. Never run it on a project whose tests or scripts can reach production.
"""

import subprocess
import sys
import time
from pathlib import Path

from adlc.sandbox.local import local_sandbox


def status(repo: Path) -> str:
    done = subprocess.run(
        ["git", "--no-optional-locks", "-C", str(repo), "status", "--short"],
        capture_output=True,
        text=True,
    )
    return done.stdout


if len(sys.argv) < 3:
    raise SystemExit("usage: real_repo.py <repo folder> <command> [args...]")
repo = Path(sys.argv[1]).expanduser().resolve()
before = status(repo)
started = time.monotonic()
with local_sandbox(repo, {"mine": sys.argv[2:]}, timeout=120) as box:
    print(f"copied to {box.path} in {time.monotonic() - started:.1f}s")
    result = box.run("mine")
    print(f"exit {result.exit_code}\n{result.output[-3000:]}")
    print("diff made by the command:", len(box.diff().splitlines()), "lines")
print("box deleted:", not box.path.exists())
print("your repo's git status unchanged:", status(repo) == before)

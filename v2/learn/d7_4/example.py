"""Tiny example: start a box, run commands in it, always remove it.

Needs the image from step 7.3 (scripts/build_sandbox.sh).
Run: uv run python learn/d7_4/example.py
"""

import subprocess

NAME, IMAGE = "d7-4-box", "adlc-sandbox-fixtures"


def docker(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["docker", *args], capture_output=True, text=True, timeout=60)


# -d: start and return at once. "sleep 60" is the box's whole life: it stops by itself.
docker("run", "-d", "--pull", "never", "--name", NAME, "--network", "none", IMAGE, "sleep", "60")
try:
    docker("exec", NAME, "sh", "-c", "echo hello > /tmp/note")
    print("second exec, same box:", docker("exec", NAME, "cat", "/tmp/note").stdout.strip())
    slow = docker("exec", NAME, "timeout", "1", "sleep", "30")
    print("a 30s job with a 1s limit: exit", slow.returncode)
finally:
    docker("rm", "-f", NAME)
print("boxes left:", docker("ps", "-aq", "--filter", f"name={NAME}").stdout.strip() or "none")

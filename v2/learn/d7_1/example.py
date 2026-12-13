"""Tiny example of a locked box: it gets no key, no internet and cannot change its system.

Needs Docker running and the redis:7-alpine image (only used as a small Linux box).
Run: uv run python learn/d7_1/example.py
"""

import os
import subprocess

os.environ["FAKE_API_KEY"] = "only-the-host-has-this"
BOX = [
    "docker",
    "run",
    "--rm",
    "--pull",
    "never",
    "--network",
    "none",
    "--read-only",
    "--user",
    "1000:1000",
    "--cap-drop",
    "ALL",
    "--entrypoint",
    "sh",
    "redis:7-alpine",
    "-c",
]


def in_box(command: str) -> str:
    done = subprocess.run([*BOX, command], capture_output=True, text=True, timeout=60)
    return (done.stdout + done.stderr).strip() or f"exit {done.returncode}"


print("host sees the key:   ", os.environ["FAKE_API_KEY"])
print("box sees the key:    ", in_box("echo ${FAKE_API_KEY:-nothing}"))
print("box reaches internet:", in_box("wget -q -T 3 -O- http://example.com"))
print("box writes a file:   ", in_box("echo x > /etc/hack"))
print("box runs as user:    ", in_box("id -u"))

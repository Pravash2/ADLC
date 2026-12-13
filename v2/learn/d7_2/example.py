"""Tiny example: a temporary folder that is always cleaned up, even after a crash.

Run: uv run python learn/d7_2/example.py
"""

import shutil
import subprocess
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path


@contextmanager
def scratch_folder() -> Iterator[Path]:
    folder = Path(tempfile.mkdtemp())
    try:
        yield folder  # the body of the `with` block runs here
    finally:
        shutil.rmtree(folder)  # runs after success AND after an exception


try:
    with scratch_folder() as box:
        done = subprocess.run(["echo", "hello; rm -rf /"], cwd=box, capture_output=True, text=True)
        print("no shell, so it is only text:", done.stdout.strip())
        raise RuntimeError("something crashed")
except RuntimeError as error:
    print("caught:", error, "| folder still there:", box.exists())

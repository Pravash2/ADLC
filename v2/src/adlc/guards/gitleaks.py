"""gitleaks on the lines a patch adds. (step 7.9)

Runs on the host, before the patch is saved or sent anywhere. It FAILS CLOSED: if the program
is missing or breaks, that is an error, never "no secrets found".
"""

import json
import os
import subprocess
import tempfile
from collections.abc import Sequence
from pathlib import Path

from adlc.guards.diff import FileDiff

ROOT = Path(__file__).resolve().parents[3]  # v2/, so the config may give a relative path
FOUND = 10  # our own exit code for "leaks found", so a crash (1) is never mistaken for it


class GitleaksError(Exception):
    """gitleaks could not give an answer."""


def locate(binary: Path) -> Path:
    path = ROOT / binary.expanduser()  # an absolute path stays as it is
    if not (path.is_file() and os.access(path, os.X_OK)):
        raise GitleaksError(f"gitleaks not found at {path}: run scripts/install_gitleaks.sh")
    return path


def _rules(program: Path, text: str, folder: str) -> list[str]:
    argv = [
        str(program), "stdin", "--no-banner", "--log-level", "error", "--redact",
        "--ignore-gitleaks-allow",  # or the agent could write "gitleaks:allow" beside a key
        "--exit-code", str(FOUND), "--report-format", "json", "--report-path", "-",
    ]  # fmt: skip
    try:
        # An empty folder and an empty env: no .gitleaks.toml or variable can relax the rules.
        done = subprocess.run(
            argv, input=text.encode(), cwd=folder, env={}, capture_output=True, timeout=60
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise GitleaksError(f"gitleaks failed: {error}") from error
    if done.returncode == 0:
        return []
    if done.returncode != FOUND:
        raise GitleaksError(f"gitleaks exited with {done.returncode}")
    try:
        return sorted({finding["RuleID"] for finding in json.loads(done.stdout)})
    except (ValueError, KeyError, TypeError) as error:
        raise GitleaksError("gitleaks gave a report we cannot read") from error


def gitleaks_violations(files: Sequence[FileDiff], binary: Path) -> list[str]:
    """One message per file and rule. The value itself is never repeated."""
    program = locate(binary)
    with tempfile.TemporaryDirectory(prefix="adlc-leaks-") as folder:
        return [
            f"possible secret (gitleaks: {rule}) added in {f.path}"
            for f in files
            if f.added
            for rule in _rules(program, "\n".join(f.added) + "\n", folder)
        ]

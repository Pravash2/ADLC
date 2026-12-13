"""Look for secrets in the lines a patch adds. (step 7.8)

A simple first net with well-known shapes. gitleaks (step 7.9) has far more rules.
The message names the file and the kind, never the value.
"""

import re
from collections.abc import Sequence

from adlc.guards.diff import FileDiff

PATTERNS = {
    "private key": r"-----BEGIN [A-Z ]*PRIVATE KEY-----",
    "AWS access key": r"\b(AKIA|ASIA)[0-9A-Z]{16}\b",
    "Anthropic or OpenAI key": r"\bsk-[A-Za-z0-9_\-]{20,}",
    "GitHub token": r"\b(ghp|gho|ghs|ghu|github_pat)_[A-Za-z0-9_]{20,}",
    "Slack token": r"\bxox[abprs]-[A-Za-z0-9\-]{10,}",
    "JSON web token": r"\beyJ[A-Za-z0-9_\-]{10,}\.eyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{5,}",
    "password in a URL": r"\b[a-z][a-z0-9+.\-]*://[^/\s:@'\"]+:[^/\s@'\"]{6,}@",
    "hard-coded secret": (
        r"(?i)(api[_-]?key|secret|token|password|passwd)\w*['\"]?\s*[:=]\s*['\"][^'\"\s]{12,}['\"]"
    ),
}
COMPILED = {kind: re.compile(pattern) for kind, pattern in PATTERNS.items()}


def secret_violations(files: Sequence[FileDiff]) -> list[str]:
    return [
        f"possible secret ({kind}) added in {f.path}"
        for f in files
        for kind, pattern in COMPILED.items()
        if any(pattern.search(line) for line in f.added)
    ]

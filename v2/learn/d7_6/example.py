"""Check the REAL location, not the text.  Run: uv run python learn/d7_6/example.py"""

import tempfile
from pathlib import Path, PurePosixPath

with tempfile.TemporaryDirectory() as folder:
    work = Path(folder).resolve() / "work"
    work.mkdir()
    (work / "sneaky").symlink_to("/etc")  # a link inside the repo that points outside

    for raw in ["src/a.py", "../secret", "sneaky/passwd", "/etc/passwd"]:
        text = f"{work}/{raw}" if not raw.startswith("/") else raw
        real = (work / raw).resolve()  # follows ".." and links
        print(
            f"{raw:15} text check: {text.startswith(str(work))!s:6}"
            f"real check: {real.is_relative_to(work)}"
        )

# .parts splits a path into names, so ".github" is never mistaken for ".git"
print(PurePosixPath(".github/ci.yml").parts, PurePosixPath("src/foo.py").stem)

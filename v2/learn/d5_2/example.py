import subprocess
import tempfile
from pathlib import Path

repo = Path(tempfile.mkdtemp())
(repo / "a.ts").write_text("const id = 1\nconst weird = '$(rm -rf ~)'\n")


def git(*args: str) -> str:
    # A LIST of arguments, no shell: "$(rm -rf ~)" below is just text to look for.
    run = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True)
    return run.stdout.strip()


git("init", "-q")
git("add", "-A")
git("-c", "user.name=x", "-c", "user.email=x@x", "commit", "-qm", "one")
sha = git("rev-parse", "HEAD")

# `-e` says "the next word is the PATTERN", so a pattern like "--output=x" is not an option.
print(git("grep", "-n", "-F", "-e", "$(rm -rf ~)", sha, "--"))  # <sha>:a.ts:2:const weird...
print(git("show", f"{sha}:a.ts").splitlines()[0])  # a file as it was at that commit

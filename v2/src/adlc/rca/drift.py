"""Code drift: has the code the RCA is about moved on since the release? (step 6.5)

The RCA was written against the release that crashed. The fix is written on the target branch,
which may be weeks ahead. So, after approval and before the fix:

    no cited file changed          -> fix on the branch head
    changed, claims still hold     -> fix, and say so in the PR
    changed, claims no longer hold -> stop: it may already be fixed ("code_moved")

A claim "still holds" when the TEXT of its line is still in the file, wherever it moved to.
Grounding alone is not enough here: it only checks that line N exists, and a changed line
still exists.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from adlc.core.models import EvidenceItem, RootCause
from adlc.evidence.git import GitError, check_sha, run_git
from adlc.rca.grounding import MIN_EVIDENCE, file_texts, normalize
from adlc.rca.safe import safe_path


def line_still_there(old: list[str], line: int, new: list[str]) -> bool:
    """Is the text of line `line` (counted from 1) of `old` still one of the lines of `new`?

    Whole lines are compared after normalize(). A blank line proves nothing, so it counts as there.
    """
    if not 1 <= line <= len(old):
        return False
    wanted = normalize(old[line - 1])
    if not wanted:
        return True
    return any(normalize(x) == wanted for x in new)


@dataclass(frozen=True)
class Verdict:
    gone: list[str]  # claims whose line is not there any more, as "<file>:<line>"
    holds: bool  # is enough of the RCA still true to fix from it?


def drift_verdict(
    evidence: list[EvidenceItem],
    old: Mapping[str, list[str]],  # file -> its lines at the release
    new: Mapping[str, list[str]],  # file -> its lines on the branch head
) -> Verdict:
    """Check every claim against the head and decide.

    A claim is gone if its file or its line's text is. The RCA holds while at least MIN_EVIDENCE
    claims are left (all of them, if it had fewer).
    """
    gone = [
        f"{item.file}:{item.line}"
        for item in evidence
        if item.file not in old
        or item.file not in new
        or not line_still_there(old[item.file], item.line, new[item.file])
    ]
    needed = min(MIN_EVIDENCE, len(evidence))
    return Verdict(gone, len(evidence) - len(gone) >= needed)


@dataclass(frozen=True)
class DriftResult:
    head: str  # the commit the fix will be written on
    changed: list[str] = field(default_factory=list)  # cited files that differ from the release
    gone: list[str] = field(default_factory=list)
    holds: bool = True


async def target_head(repo: Path, branch: str) -> str:
    """The newest commit of the target branch in the local clone: origin/<branch> if the clone
    has it, else the local branch. Nothing is fetched. GitError if neither exists."""
    for ref in (f"refs/remotes/origin/{branch}", f"refs/heads/{branch}"):
        found = await run_git(repo, "rev-parse", "--verify", "--quiet", ref, ok=(0, 1))
        if found.strip():
            return check_sha(found.strip())
    raise GitError(f"rev-parse: no branch {branch!r} in the clone")


def clean_paths(paths: list[str]) -> list[str]:
    """The paths the model named that are safe to hand to git, each once."""
    found = []
    for path in dict.fromkeys(paths):
        try:
            found.append(safe_path(path))
        except ValueError:
            continue
    return found


async def changed_files(repo: Path, base: str, head: str, paths: list[str]) -> list[str]:
    if not paths:
        return []
    out = await run_git(
        repo,
        "--literal-pathspecs",  # a file name is a name, never a pattern
        "diff",
        "--name-only",
        "--no-renames",  # a renamed file shows as gone, which is what it is for the RCA
        check_sha(base),
        check_sha(head),
        "--",
        *paths,
    )
    return out.splitlines()


async def check_drift(repo: Path, branch: str, base: str, rca: RootCause) -> DriftResult:
    head = await target_head(repo, branch)
    paths = clean_paths([*rca.files_to_change, *(item.file for item in rca.evidence)])
    changed = await changed_files(repo, base, head, paths)
    if not changed:
        return DriftResult(head)
    old = {p: t.split("\n") for p, t in (await file_texts(repo, base, paths)).items()}
    new = {p: t.split("\n") for p, t in (await file_texts(repo, head, paths)).items()}
    verdict = drift_verdict(rca.evidence, old, new)
    # a file the fix was meant to edit has disappeared: the plan no longer fits the code
    lost = [p for p in rca.files_to_change if p in old and p not in new]
    return DriftResult(head, changed, [*verdict.gone, *lost], verdict.holds and not lost)

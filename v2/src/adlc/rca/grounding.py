"""Grounding: check what the model claims against what we really have.

A model can write a confident root cause that cites a file that does not exist, a line past
the end of a file, or a log line nobody logged. Before a human reads the RCA, every claim is
checked against the clone (at the release commit) and the evidence pack. A claim that fails is
dropped, and an RCA left with fewer than two good claims is marked low confidence.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from adlc.core.models import Confidence, EvidenceItem, EvidencePack, RootCause
from adlc.evidence.git import GitError, check_sha, run_git
from adlc.rca.safe import safe_path

NORMAL_FILE_MODES = {"100644", "100755"}  # git's modes for a plain and an executable file
MAX_FILE_BYTES = 1_000_000  # a bigger file is not counted
MIN_EVIDENCE = 2  # fewer kept claims than this and the RCA is "low" confidence


@dataclass(frozen=True)
class Grounding:
    kept: list[EvidenceItem]  # the claims that checked out, in the model's order
    dropped: list[str]  # one reason per dropped claim, like 'src/a.ts:99: line is past the end'
    confidence: Confidence  # what the RCA's confidence should be now


def normalize(text: str) -> str:
    """Collapse every run of spaces, tabs and newlines to one space. A quote the model copied
    may differ from the log in whitespace only."""
    return " ".join(text.split())


def log_texts(pack: EvidencePack) -> list[str]:
    """Every log line the model could have quoted: the pack's logs and the crash's breadcrumbs
    (already redacted: the model saw the redacted text, so it quotes the redacted text).
    """
    lines = [x.message for x in pack.logs] + [x.message for x in pack.event.breadcrumbs]
    return [normalize(x) for x in lines]


def ground_rca(rca: RootCause, line_counts: Mapping[str, int], logs: list[str]) -> Grounding:
    """Check every EvidenceItem of `rca`.

    `line_counts` maps a file path to how many lines that file has at the release commit; a
    file that is not in it does not exist. `logs` are the normalized log lines (see log_texts).

    A claim is dropped, with a reason (checked in this order), when:
      - its file is not in line_counts            -> '<file>:<line>: file not found'
      - its line is past the last line            -> '<file>:<line>: line is past the end
                                                      (<n> lines)'
      - it has a log_quote (not empty or only spaces) that is not found inside any of `logs`
        after normalize()                          -> '<file>:<line>: quote not in the evidence'
    The confidence is "low" if fewer than MIN_EVIDENCE claims are kept. Otherwise it stays what
    the model said. It is never raised: a model that said "low" stays "low".

    # TODO(pravash): write it. Walk the items once, collect `kept` and `dropped`.
    #   — hint: any(wanted in text for text in logs) for "found inside"; the reason strings must
    #     match exactly (the tests compare them); Grounding(kept, dropped, confidence)
    """
    kept: list[EvidenceItem] = []
    dropped: list[str] = []
    for item in rca.evidence:
        where = f"{item.file}:{item.line}"
        if item.file not in line_counts:
            dropped.append(f"{where}: file not found")
        elif item.line > line_counts[item.file]:
            dropped.append(f"{where}: line is past the end ({line_counts[item.file]} lines)")
        elif (quote := normalize(item.log_quote)) and not any(quote in text for text in logs):
            dropped.append(f"{where}: quote not in the evidence")
        else:
            kept.append(item)
    confidence: Confidence = "low" if len(kept) < MIN_EVIDENCE else rca.confidence
    return Grounding(kept, dropped, confidence)


def count_lines(text: str) -> int:
    """How many lines a file has. A final newline does not add an empty line; '' has none."""
    lines = text.split("\n")
    if lines[-1] == "":
        lines.pop()
    return len(lines)


async def file_texts(repo: Path, sha: str, paths: list[str]) -> dict[str, str]:
    """The text of each of `paths` as it was at commit `sha`. A path that is not a normal text
    file there (missing, a folder, a symlink, binary, unsafe, or over 1 MB) is left out. The
    model chose the paths, so each is checked first."""
    check_sha(sha)
    texts: dict[str, str] = {}
    for path in dict.fromkeys(paths):  # each path once, in order
        try:
            clean = safe_path(path)
            spec = f"{sha}:{clean}"
            listing = await run_git(repo, "ls-tree", sha, "--", clean)
            if listing.split(" ", 1)[0] not in NORMAL_FILE_MODES:  # not a file, or a symlink
                continue
            if int((await run_git(repo, "cat-file", "-s", spec)).strip()) > MAX_FILE_BYTES:
                continue
            text = await run_git(repo, "show", spec)
        except (ValueError, GitError):
            continue
        if "\x00" not in text:
            texts[path] = text
    return texts


async def file_line_counts(repo: Path, sha: str, paths: list[str]) -> dict[str, int]:
    """Line count of each of `paths` at commit `sha`. A path file_texts leaves out is missing
    here too, so grounding treats it as 'file not found'."""
    texts = await file_texts(repo, sha, paths)
    return {path: count_lines(text) for path, text in texts.items()}


async def ground_from_repo(rca: RootCause, pack: EvidencePack, repo: Path) -> Grounding:
    """Ground `rca` against the real repo at the pack's release commit and the pack's logs."""
    counts = await file_line_counts(repo, pack.base_sha, [e.file for e in rca.evidence])
    return ground_rca(rca, counts, log_texts(pack))


def apply_grounding(rca: RootCause, grounding: Grounding) -> RootCause | None:
    """The RCA with only the claims that checked out and the grounded confidence. None when
    no claim survived: there is nothing left to show a human."""
    if not grounding.kept:
        return None
    return rca.model_copy(update={"evidence": grounding.kept, "confidence": grounding.confidence})

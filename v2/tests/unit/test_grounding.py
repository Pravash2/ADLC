from adlc.core.models import ErrorEvent, EvidenceItem, EvidencePack, LogLine, RootCause
from adlc.rca.grounding import Grounding, ground_rca, log_texts, normalize

COUNTS = {"src/answer.ts": 10, "src/other.ts": 3, "empty.ts": 0}
LOGS = ["lookup failed for q-42, user [REDACTED_EMAIL]", "cache miss for user 17"]


def item(file: str = "src/answer.ts", line: int = 5, quote: str = "") -> EvidenceItem:
    return EvidenceItem(claim="c", file=file, line=line, log_quote=quote)


def rca(items: list[EvidenceItem], confidence: str = "high") -> RootCause:
    return RootCause(
        summary="The lookup crashes when the id is unknown.",
        evidence=items,
        ruled_out=[],
        fix_plan="Use a default value.",
        files_to_change=["src/answer.ts"],
        confidence=confidence,  # type: ignore[arg-type]
    )


def ground(items: list[EvidenceItem], confidence: str = "high") -> Grounding:
    return ground_rca(rca(items, confidence), COUNTS, LOGS)


# --- files and lines --------------------------------------------------------------------------


def test_good_claims_are_all_kept_and_confidence_stays() -> None:
    result = ground([item(line=5), item("src/other.ts", 3)])
    assert [(x.file, x.line) for x in result.kept] == [("src/answer.ts", 5), ("src/other.ts", 3)]
    assert result.dropped == []
    assert result.confidence == "high"


def test_the_first_and_the_last_line_of_a_file_are_inside_it() -> None:
    result = ground([item(line=1), item(line=10)])
    assert len(result.kept) == 2 and result.dropped == []


def test_a_file_that_does_not_exist_is_dropped_with_a_reason() -> None:
    result = ground([item("src/made_up.ts", 1), item(line=2), item(line=3)])
    assert result.dropped == ["src/made_up.ts:1: file not found"]
    assert len(result.kept) == 2


def test_a_line_past_the_end_is_dropped_and_the_reason_says_how_long_the_file_is() -> None:
    result = ground([item(line=11), item(line=1), item(line=2)])
    assert result.dropped == ["src/answer.ts:11: line is past the end (10 lines)"]


def test_every_line_of_an_empty_file_is_past_the_end() -> None:
    result = ground([item("empty.ts", 1), item(line=1), item(line=2)])
    assert result.dropped == ["empty.ts:1: line is past the end (0 lines)"]


def test_file_names_are_matched_exactly() -> None:
    result = ground([item("./src/answer.ts", 1), item("SRC/answer.ts", 1), item(line=1)])
    assert [x.file for x in result.kept] == ["src/answer.ts"]
    assert len(result.dropped) == 2


# --- quotes -----------------------------------------------------------------------------------


def test_a_quote_that_is_in_a_log_line_is_kept_even_if_it_is_only_part_of_the_line() -> None:
    result = ground([item(quote="lookup failed for q-42"), item(line=2, quote="cache miss")])
    assert result.dropped == [] and len(result.kept) == 2


def test_a_quote_that_is_not_in_the_logs_drops_the_claim() -> None:
    result = ground([item(quote="the database exploded"), item(line=2), item(line=3)])
    assert result.dropped == ["src/answer.ts:5: quote not in the evidence"]


def test_whitespace_differences_in_a_quote_do_not_matter() -> None:
    result = ground([item(quote="  lookup   failed\tfor q-42 "), item(line=2)])
    assert result.dropped == []


def test_an_empty_or_blank_quote_means_there_is_no_quote_to_check() -> None:
    result = ground([item(quote=""), item(line=2, quote="   \n ")])
    assert result.dropped == []


def test_a_quote_is_case_sensitive() -> None:
    assert len(ground([item(quote="LOOKUP FAILED"), item(line=2)]).dropped) == 1


def test_the_file_problem_is_reported_before_the_quote_problem() -> None:
    result = ground([item("nope.ts", 1, quote="never logged"), item(line=1), item(line=2)])
    assert result.dropped == ["nope.ts:1: file not found"]


def test_the_line_problem_is_reported_before_the_quote_problem() -> None:
    result = ground([item(line=99, quote="never logged"), item(line=1), item(line=2)])
    assert result.dropped == ["src/answer.ts:99: line is past the end (10 lines)"]


# --- confidence -------------------------------------------------------------------------------


def test_fewer_than_two_kept_claims_makes_it_low() -> None:
    result = ground([item(line=1), item("nope.ts", 1)])
    assert len(result.kept) == 1 and result.confidence == "low"


def test_exactly_two_kept_claims_keep_the_models_confidence() -> None:
    assert ground([item(line=1), item(line=2)], "medium").confidence == "medium"


def test_no_claim_left_is_low_and_nothing_is_kept() -> None:
    result = ground([item("a.ts", 1), item("b.ts", 1)])
    assert result.kept == [] and result.confidence == "low" and len(result.dropped) == 2


def test_confidence_is_never_raised() -> None:
    assert ground([item(line=1), item(line=2), item(line=3)], "low").confidence == "low"


def test_the_order_of_kept_claims_is_the_models_order() -> None:
    result = ground([item("src/other.ts", 2), item(line=9), item(line=1)])
    assert [(x.file, x.line) for x in result.kept] == [
        ("src/other.ts", 2),
        ("src/answer.ts", 9),
        ("src/answer.ts", 1),
    ]


def test_the_input_rca_is_not_changed() -> None:
    original = rca([item(line=1), item("nope.ts", 1)])
    ground_rca(original, COUNTS, LOGS)
    assert len(original.evidence) == 2 and original.confidence == "high"


# --- helpers ----------------------------------------------------------------------------------


def test_normalize_collapses_every_kind_of_whitespace() -> None:
    assert normalize("  a \t b\n\n c  ") == "a b c"


def test_log_texts_has_the_pack_logs_and_the_breadcrumbs_normalized() -> None:
    pack = EvidencePack(
        base_sha="a" * 40,
        event=ErrorEvent(
            error_id="1",
            title="t",
            first_seen="2026-12-08T09:58:00Z",
            breadcrumbs=[LogLine(ts="x", level="info", message="tapped   Send")],
        ),
        logs=[LogLine(ts="y", level="ERROR", message="lookup\nfailed")],
    )
    assert log_texts(pack) == ["lookup failed", "tapped Send"]


# --- the git side -----------------------------------------------------------------------------

from pathlib import Path  # noqa: E402

import pytest  # noqa: E402

from adlc.rca.grounding import (  # noqa: E402
    apply_grounding,
    count_lines,
    file_line_counts,
    ground_from_repo,
)
from tests.gitrepo import commit, git  # noqa: E402


@pytest.mark.parametrize(
    ("text", "count"),
    [("", 0), ("\n", 1), ("a", 1), ("a\n", 1), ("a\nb", 2), ("a\nb\n", 2), ("a\n\nb\n", 3)],
)
def test_count_lines_matches_how_read_file_numbers_lines(text: str, count: int) -> None:
    assert count_lines(text) == count


def make_repo(tmp_path: Path) -> tuple[Path, str, str]:
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    release = commit(
        repo,
        "release",
        "2026-12-01T10:00:00+00:00",
        {"src/a.ts": "1\n2\n3\n", "src/deep/b.ts": "only\n"},
    )
    (repo / "src/bin.dat").write_bytes(b"a\x00b")
    (repo / "src/link").symlink_to("a.ts")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "binary and link", when="2026-12-01T11:00:00+00:00")
    release = git(repo, "rev-parse", "HEAD")
    later = commit(
        repo, "later", "2026-12-02T10:00:00+00:00", {"src/a.ts": "1\n2\n3\n4\n5\n", "new.ts": "x\n"}
    )
    return repo, release, later


async def test_line_counts_come_from_the_release_commit_not_the_newest(tmp_path: Path) -> None:
    repo, release, later = make_repo(tmp_path)
    assert await file_line_counts(repo, release, ["src/a.ts", "src/deep/b.ts"]) == {
        "src/a.ts": 3,
        "src/deep/b.ts": 1,
    }
    assert (await file_line_counts(repo, later, ["src/a.ts"]))["src/a.ts"] == 5
    assert "new.ts" not in await file_line_counts(repo, release, ["new.ts"])  # added later


@pytest.mark.parametrize(
    "path",
    ["src", "nope.ts", "../x", "/etc/passwd", "-x", "src/bin.dat", "", "a\nb", "src/link"],
)
async def test_a_path_that_is_not_a_normal_text_file_is_left_out(tmp_path: Path, path: str) -> None:
    repo, release, _ = make_repo(tmp_path)
    counts = await file_line_counts(repo, release, [path, "src/a.ts"])
    assert counts == {"src/a.ts": 3}


async def test_a_file_over_one_megabyte_is_left_out(tmp_path: Path) -> None:
    repo = tmp_path / "r"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    sha = commit(repo, "c", "2026-12-01T10:00:00+00:00", {"big.txt": "x\n" * 600_000})
    assert await file_line_counts(repo, sha, ["big.txt"]) == {}


async def test_each_path_is_looked_up_once_and_a_bad_sha_is_refused(tmp_path: Path) -> None:
    repo, release, _ = make_repo(tmp_path)
    assert await file_line_counts(repo, release, ["src/a.ts"] * 3) == {"src/a.ts": 3}
    with pytest.raises(ValueError):
        await file_line_counts(repo, "main", ["src/a.ts"])


def pack_for(sha: str) -> EvidencePack:
    return EvidencePack(
        base_sha=sha,
        event=ErrorEvent(error_id="1", title="t", first_seen="2026-12-08T09:58:00Z"),
        logs=[LogLine(ts="x", level="ERROR", message="lookup failed for q-42")],
    )


async def test_ground_from_repo_checks_files_lines_and_quotes_together(tmp_path: Path) -> None:
    repo, release, _ = make_repo(tmp_path)
    claims = rca(
        [
            item("src/a.ts", 3, quote="lookup failed"),  # ok
            item("src/a.ts", 5),  # exists only in the later commit: past the end at the release
            item("new.ts", 1),  # added after the release
            item("src/deep/b.ts", 1, quote="never logged"),
        ]
    )
    result = await ground_from_repo(claims, pack_for(release), repo)
    assert [(x.file, x.line) for x in result.kept] == [("src/a.ts", 3)]
    assert result.dropped == [
        "src/a.ts:5: line is past the end (3 lines)",
        "new.ts:1: file not found",
        "src/deep/b.ts:1: quote not in the evidence",
    ]
    assert result.confidence == "low"


# --- apply_grounding --------------------------------------------------------------------------


def test_apply_grounding_keeps_only_the_good_claims_and_the_new_confidence() -> None:
    claims = rca([item(line=1), item("nope.ts", 1), item(line=2)], "high")
    final = apply_grounding(claims, ground_rca(claims, COUNTS, LOGS))
    assert final is not None
    assert [x.line for x in final.evidence] == [1, 2] and final.confidence == "high"
    assert final.summary == claims.summary and final.fix_plan == claims.fix_plan


def test_apply_grounding_lowers_the_confidence_when_too_few_claims_are_left() -> None:
    claims = rca([item(line=1), item("nope.ts", 1)], "high")
    final = apply_grounding(claims, ground_rca(claims, COUNTS, LOGS))
    assert final is not None and final.confidence == "low" and len(final.evidence) == 1


def test_apply_grounding_gives_none_when_nothing_is_left() -> None:
    claims = rca([item("a.ts", 1)])
    assert apply_grounding(claims, ground_rca(claims, COUNTS, LOGS)) is None


def test_apply_grounding_does_not_change_the_original() -> None:
    claims = rca([item(line=1), item("nope.ts", 1)], "high")
    apply_grounding(claims, ground_rca(claims, COUNTS, LOGS))
    assert len(claims.evidence) == 2 and claims.confidence == "high"

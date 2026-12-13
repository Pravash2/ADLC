import pytest

from adlc.core.enums import ArtifactKind, RunStatus
from adlc.fakes import MemoryRecorder


async def test_outcomes_map_to_run_statuses() -> None:
    rec = MemoryRecorder()
    for key, outcome in [("A", "merged"), ("B", "not_code_bug"), ("C", "triage_failed"),
                         ("D", "evidence_failed"), ("E", "budget"), ("F", "rejected")]:  # fmt: skip
        await rec.start(key, "t", "r", "m")
        await rec.finish(key, outcome)
    assert {k: v[-1] for k, v in rec.runs.items()} == {
        "A": RunStatus.succeeded,
        "B": RunStatus.succeeded,  # a hand-back is the harness doing its job
        "C": RunStatus.failed,
        "D": RunStatus.failed,
        "E": RunStatus.stopped_limit,
        "F": RunStatus.succeeded,
    }


async def test_artifact_ids_are_not_reused() -> None:
    rec = MemoryRecorder()
    await rec.start("A", "t", "r", "m")
    first = await rec.artifact("A", ArtifactKind.rca, {"x": 1})
    second = await rec.artifact("A", ArtifactKind.rca, {"x": 2})
    assert first != second
    assert (await rec.load(first))["x"] == 1


async def test_loading_an_unknown_artifact_is_an_error() -> None:
    with pytest.raises(KeyError):
        await MemoryRecorder().load("nope")

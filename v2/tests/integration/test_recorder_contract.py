"""The same behaviour from the in-memory recorder and the Postgres one."""

import uuid

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from adlc.core.enums import ArtifactKind, Decision, Gate, Role
from adlc.db.recorder import PostgresRecorder
from adlc.db.tables import Approval, User
from adlc.fakes import MemoryRecorder
from adlc.ports import Recorder
from tests.conftest import Seed

EMAIL = "priya.sharma@" + "example.com"


@pytest.fixture(params=["memory", "postgres"])
async def rec(request: pytest.FixtureRequest, session: AsyncSession, seed: Seed) -> Recorder:
    if request.param == "memory":
        return MemoryRecorder()
    await session.commit()
    sessions = async_sessionmaker(session.bind, expire_on_commit=False)  # type: ignore[arg-type]
    return PostgresRecorder(sessions, seed.org_a)


async def test_events_come_back_in_order_with_their_details(rec: Recorder) -> None:
    await rec.start("BUG-1", "crash", "mobile-app", "m")
    await rec.event("BUG-1", "claim", {"seconds": 0.1})
    await rec.event("BUG-1", "triage", {"seconds": 0.2, "usd": "0.00012", "model": "m"})
    assert await rec.events("BUG-1") == [
        ("claim", {"seconds": 0.1}),
        ("triage", {"seconds": 0.2, "usd": "0.00012", "model": "m"}),
    ]


async def test_an_event_before_start_is_an_error(rec: Recorder) -> None:
    with pytest.raises(LookupError):
        await rec.event("BUG-1", "claim", {})
    with pytest.raises(LookupError):
        await rec.artifact("BUG-1", ArtifactKind.rca, {})


async def test_events_of_one_ticket_do_not_mix_with_another(rec: Recorder) -> None:
    await rec.start("BUG-1", "a", "r", "m")
    await rec.start("BUG-2", "b", "r", "m")
    await rec.event("BUG-1", "claim", {})
    assert await rec.events("BUG-2") == []


async def test_an_artifact_is_saved_and_loaded_by_its_id(rec: Recorder) -> None:
    await rec.start("BUG-1", "crash", "r", "m")
    saved = await rec.artifact("BUG-1", ArtifactKind.evidence_pack, {"base_sha": "a" * 40, "n": 3})
    assert await rec.load(saved) == {"base_sha": "a" * 40, "n": 3}


async def test_two_artifacts_get_two_ids(rec: Recorder) -> None:
    await rec.start("BUG-1", "crash", "r", "m")
    one = await rec.artifact("BUG-1", ArtifactKind.rca, {"v": 1})
    two = await rec.artifact("BUG-1", ArtifactKind.rca, {"v": 2})
    assert one != two
    assert (await rec.load(one))["v"] == 1
    assert (await rec.load(two))["v"] == 2


async def test_an_artifact_is_redacted_before_it_is_stored_but_ids_are_not(rec: Recorder) -> None:
    await rec.start("BUG-1", "crash", "r", "m")
    sha = "1234567890123456" + "abcdef" * 4  # 16 digits inside an id: not a card number
    saved = await rec.artifact(
        "BUG-1",
        ArtifactKind.test_log,
        {"base_sha": sha, "log": [f"user {EMAIL} failed"], "nested": {"note": f"ping {EMAIL}"}},
    )
    stored = await rec.load(saved)
    assert "example.com" not in str(stored)
    assert "[REDACTED_EMAIL]" in stored["log"][0]
    assert stored["base_sha"] == sha


async def test_an_unknown_artifact_id_is_an_error(rec: Recorder) -> None:
    with pytest.raises(LookupError):
        await rec.load(str(uuid.uuid4()))


async def test_a_repeated_start_keeps_the_run_in_progress(rec: Recorder) -> None:
    await rec.start("BUG-1", "crash", "r", "m")
    await rec.event("BUG-1", "claim", {})
    await rec.start("BUG-1", "crash", "r", "m")  # a repeated claim after a crash
    assert [n for n, _ in await rec.events("BUG-1")] == ["claim"]


async def test_after_finish_the_next_start_is_a_fresh_run_with_a_clean_log(rec: Recorder) -> None:
    await rec.start("BUG-1", "crash", "r", "m")
    await rec.event("BUG-1", "claim", {})
    await rec.finish("BUG-1", "not_code_bug")
    await rec.start("BUG-1", "crash", "r", "m")
    assert await rec.events("BUG-1") == []


# --- the duplicate lookup ------------------------------------------------------------------------


async def seen_error(rec: Recorder, key: str, signature: str = "svc:sentry:1") -> None:
    await rec.start(key, "t", "r", "m")
    await rec.event(key, "claim", {})
    await rec.event(key, "evidence", {"signature": signature})


async def test_an_open_run_with_the_same_signature_is_found(rec: Recorder) -> None:
    await seen_error(rec, "BUG-1")
    assert await rec.find_active("svc:sentry:1", "BUG-2") == "BUG-1"


async def test_the_same_ticket_is_not_its_own_duplicate(rec: Recorder) -> None:
    await seen_error(rec, "BUG-1")
    assert await rec.find_active("svc:sentry:1", "BUG-1") is None


async def test_another_signature_is_not_a_duplicate(rec: Recorder) -> None:
    await seen_error(rec, "BUG-1")
    assert await rec.find_active("svc:sentry:2", "BUG-2") is None


async def test_a_finished_run_is_not_a_duplicate_any_more(rec: Recorder) -> None:
    await seen_error(rec, "BUG-1")
    await rec.finish("BUG-1", "rejected")
    assert await rec.find_active("svc:sentry:1", "BUG-2") is None


async def test_a_signature_seen_by_a_node_other_than_evidence_does_not_count(rec: Recorder) -> None:
    await rec.start("BUG-1", "t", "r", "m")
    await rec.event("BUG-1", "triage", {"signature": "svc:sentry:1"})
    assert await rec.find_active("svc:sentry:1", "BUG-2") is None


async def test_the_oldest_open_run_is_the_one_named(rec: Recorder) -> None:
    await seen_error(rec, "BUG-1")
    await seen_error(rec, "BUG-3")
    assert await rec.find_active("svc:sentry:1", "BUG-2") == "BUG-1"


async def test_the_first_decision_at_a_gate_wins(rec: Recorder) -> None:
    await rec.start("BUG-1", "a", "r", "m")
    assert await rec.approval("BUG-1", Gate.rca, Decision.approved, "Sam Lee") is True
    assert await rec.approval("BUG-1", Gate.rca, Decision.rejected, "priya") is False
    assert await rec.approval("BUG-1", Gate.merge, Decision.approved, "Sam Lee") is True


async def test_a_new_run_of_the_same_ticket_may_be_decided_again(rec: Recorder) -> None:
    await rec.start("BUG-1", "a", "r", "m")
    await rec.approval("BUG-1", Gate.rca, Decision.rejected, "sam")
    await rec.finish("BUG-1", "rejected")
    await rec.start("BUG-1", "a", "r", "m")
    assert await rec.approval("BUG-1", Gate.rca, Decision.approved, "sam") is True


async def test_a_decision_before_start_is_an_error(rec: Recorder) -> None:
    with pytest.raises(LookupError):
        await rec.approval("BUG-9", Gate.rca, Decision.approved, "sam")


async def test_the_postgres_row_names_the_person_and_hides_personal_data(
    session: AsyncSession, seed: Seed
) -> None:
    await session.commit()
    sessions = async_sessionmaker(session.bind, expire_on_commit=False)  # type: ignore[arg-type]
    rec = PostgresRecorder(sessions, seed.org_a)
    await rec.start("BUG-1", "a", "r", "m")
    await rec.approval("BUG-1", Gate.rca, Decision.rejected, "Sam Lee", f"ask {EMAIL}")
    async with sessions() as fresh:
        row, user = (
            await fresh.execute(select(Approval, User).join(User, Approval.decided_by == User.id))
        ).one()
    assert (row.gate, row.decision, row.org_id) == (Gate.rca, Decision.rejected, seed.org_a)
    assert (user.name, user.email, user.role) == ("Sam Lee", "sam-lee@local.invalid", Role.approver)
    assert row.comment is not None and EMAIL not in row.comment

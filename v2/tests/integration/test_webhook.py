import asyncio
import json
from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from adlc.cli import run_cli
from adlc.db.tables import Event
from adlc.db.wake import listen_for_wake
from adlc.webhook import IDENTIFIER_HEADER, SIGNATURE_HEADER, create_app, sign
from tests import conftest
from tests.conftest import Seed

SECRET = "s3cret"


def payload(key: str = "SCRUM-7", event: str = "jira:issue_updated", **extra: Any) -> bytes:
    return json.dumps({"webhookEvent": event, "issue": {"key": key}, **extra}).encode()


@pytest.fixture
async def client(session: AsyncSession, seed: Seed) -> AsyncIterator[httpx.AsyncClient]:
    await session.commit()
    sessions = async_sessionmaker(session.bind, expire_on_commit=False)  # type: ignore[arg-type]
    app = create_app(sessions, seed.org_a, SECRET, "SCRUM")
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


async def post(
    client: httpx.AsyncClient, body: bytes, signature: str | None = None, **headers: str
) -> httpx.Response:
    sent = {SIGNATURE_HEADER: signature if signature is not None else sign(SECRET, body)}
    return await client.post("/webhooks/jira", content=body, headers={**sent, **headers})


async def count(session: AsyncSession, seed: Seed) -> int:
    stmt = select(func.count()).where(Event.org_id == seed.org_a, Event.action == "webhook.jira")
    return (await session.execute(stmt)).scalar_one()


async def test_a_signed_webhook_is_stored_as_one_event(
    client: httpx.AsyncClient, session: AsyncSession, seed: Seed
) -> None:
    reply = await post(client, payload())
    assert (reply.status_code, reply.json()) == (200, {"status": "accepted"})
    event = (
        await session.execute(select(Event).where(Event.action == "webhook.jira"))
    ).scalar_one()
    assert event.payload == {"issue": "SCRUM-7", "event": "jira:issue_updated"}
    assert event.source == "webhook"
    assert event.actor_type == "webhook"


async def test_the_same_webhook_delivered_twice_is_processed_once(
    client: httpx.AsyncClient, session: AsyncSession, seed: Seed
) -> None:
    body = payload()
    assert (await post(client, body)).json() == {"status": "accepted"}
    assert (await post(client, body)).json() == {"status": "duplicate"}  # Jira retried
    assert await count(session, seed) == 1


async def test_two_updates_of_the_same_ticket_are_two_events(
    client: httpx.AsyncClient, session: AsyncSession, seed: Seed
) -> None:
    await post(client, payload(timestamp=1))
    await post(client, payload(timestamp=2))
    assert await count(session, seed) == 2


async def test_jiras_identifier_header_dedupes_even_when_the_body_differs(
    client: httpx.AsyncClient, session: AsyncSession, seed: Seed
) -> None:
    await post(client, payload(timestamp=1), **{IDENTIFIER_HEADER: "abc"})
    again = await post(client, payload(timestamp=2), **{IDENTIFIER_HEADER: "abc"})
    assert again.json() == {"status": "duplicate"}
    assert await count(session, seed) == 1


async def test_a_bad_or_missing_signature_is_refused_and_stores_nothing(
    client: httpx.AsyncClient, session: AsyncSession, seed: Seed
) -> None:
    body = payload()
    assert (await post(client, body, signature="sha256=bad")).status_code == 401
    bare = await client.post("/webhooks/jira", content=body)  # no signature header at all
    assert bare.status_code == 401
    assert await count(session, seed) == 0


async def test_other_projects_and_other_events_are_ignored_with_200(
    client: httpx.AsyncClient, session: AsyncSession, seed: Seed
) -> None:
    other_project = await post(client, payload(key="OTHER-1"))
    other_event = await post(client, payload(event="comment_created"))
    assert other_project.json() == other_event.json() == {"status": "ignored"}
    assert other_project.status_code == other_event.status_code == 200  # so Jira does not retry
    assert await count(session, seed) == 0


async def test_garbage_is_a_400_and_a_huge_body_a_413(
    client: httpx.AsyncClient, session: AsyncSession, seed: Seed
) -> None:
    assert (await post(client, b"not json")).status_code == 400
    assert (await post(client, b'{"issue": {}}')).status_code == 400
    assert (
        await post(client, b'{"webhookEvent": 5, "issue": {"key": "SCRUM-1"}}')
    ).status_code == 400
    assert (await post(client, b"x" * 1_000_001)).status_code == 413
    assert await count(session, seed) == 0


async def test_a_new_webhook_rings_the_runner_and_a_duplicate_does_not(
    client: httpx.AsyncClient,
) -> None:
    wake = asyncio.Event()
    async with listen_for_wake(conftest.test_database_url(), wake) as listening:
        assert listening is True
        body = payload()
        await post(client, body)
        await asyncio.wait_for(wake.wait(), timeout=5)  # the doorbell rang
        wake.clear()
        await post(client, body)  # duplicate
        await asyncio.sleep(0.3)
        assert not wake.is_set()  # no second ring


async def test_the_webhook_command_needs_its_secret(
    monkeypatch: pytest.MonkeyPatch, session: object, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("DATABASE_URL", conftest.test_database_url())
    monkeypatch.delenv("JIRA_WEBHOOK_SECRET", raising=False)
    assert await run_cli(["webhook"]) == 1
    assert "JIRA_WEBHOOK_SECRET" in capsys.readouterr().out

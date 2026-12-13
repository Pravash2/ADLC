"""`adlc webhook`: a small HTTP receiver for Jira webhooks.

Jira calls POST /webhooks/jira when a ticket changes. We check the signature, keep one event
per delivery, and ring the runner's doorbell. The payload is only a nudge: the runner reads the
ticket from Jira itself, so a forged or odd payload can at worst cause an early poll.

Polling stays the fallback, so this process being down loses nothing, only speed.
"""

import hashlib
import hmac
import json
import uuid
from typing import Any

import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from adlc.db.webhooks import record_webhook

SIGNATURE_HEADER = "X-Hub-Signature"  # value: "sha256=<hex of HMAC-SHA256(secret, body)>"
IDENTIFIER_HEADER = "X-Atlassian-Webhook-Identifier"  # same on every retry, when Jira sends it
INTERESTING = ("jira:issue_created", "jira:issue_updated")
MAX_BODY = 1_000_000  # bytes; a ticket webhook is a few KB


def sign(secret: str, body: bytes) -> str:
    """The header value Jira (or a test) sends for this body."""
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def verify_signature(secret: str, body: bytes, header: str | None) -> bool:
    if not header:
        return False
    # compare_digest takes the same time however many characters match (no timing leak)
    return hmac.compare_digest(sign(secret, body).encode(), header.encode())


def dedupe_key_for(body: bytes, identifier: str | None) -> str:
    """A name for this delivery. A retry has the same identifier, or else the same bytes."""
    if identifier:
        return f"webhook:jira:{identifier}"
    return "webhook:jira:" + hashlib.sha256(body).hexdigest()[:40]


def create_app(
    sessions: async_sessionmaker[AsyncSession], org_id: uuid.UUID, secret: str, project: str
) -> FastAPI:
    app = FastAPI(title="adlc webhook")

    def reply(status: int, text: str) -> JSONResponse:
        return JSONResponse({"status": text}, status_code=status)

    @app.post("/webhooks/jira")
    async def jira(request: Request) -> JSONResponse:
        body = await request.body()
        if len(body) > MAX_BODY:
            return reply(413, "too large")
        if not verify_signature(secret, body, request.headers.get(SIGNATURE_HEADER)):
            return reply(401, "bad signature")
        try:
            data: Any = json.loads(body)
            event = data["webhookEvent"]
            issue_key = data["issue"]["key"]
            if not isinstance(event, str) or not isinstance(issue_key, str):
                raise TypeError
        except (ValueError, KeyError, TypeError):
            return reply(400, "not a Jira issue webhook")
        if event not in INTERESTING or not issue_key.startswith(f"{project}-"):
            return reply(200, "ignored")  # not for us; 200 so Jira does not retry
        key = dedupe_key_for(body, request.headers.get(IDENTIFIER_HEADER))
        is_new = await record_webhook(sessions, org_id, key, issue_key, event)
        return reply(200, "accepted" if is_new else "duplicate")

    return app


async def run_webhook(
    sessions: async_sessionmaker[AsyncSession],
    org_id: uuid.UUID,
    secret: str,
    project: str,
    host: str,
    port: int,
) -> None:
    app = create_app(sessions, org_id, secret, project)
    await uvicorn.Server(uvicorn.Config(app, host=host, port=port, log_level="info")).serve()

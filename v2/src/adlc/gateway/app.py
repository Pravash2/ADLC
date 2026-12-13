"""The model gateway: the only thing the box can talk to. (step 7.5)

    box --(no key)--> gateway --(adds the key)--> model API

It forwards model calls only, for one model, until the money cap is reached. It logs tokens and
cost, never the text. This file runs alone inside its own container, so it imports nothing from
the rest of adlc.
"""

import json
import os
import sys
from collections.abc import AsyncIterator, Mapping
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

import httpx2
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, Response, StreamingResponse
from starlette.routing import Route

MESSAGES = "/v1/messages"
COUNT_TOKENS = "/v1/messages/count_tokens"  # free: it only counts
ALLOWED_PATHS = (MESSAGES, COUNT_TOKENS)
FORWARD_HEADERS = ("content-type", "accept", "anthropic-version", "anthropic-beta")
BACK_HEADERS = ("content-type", "request-id", "retry-after")
MAX_BODY = 5 * 1024 * 1024
USAGE_PRICES = {  # the API's name for a token count -> our name for its price
    "input_tokens": "input",
    "cache_creation_input_tokens": "cache_write",
    "cache_read_input_tokens": "cache_read",
    "output_tokens": "output",
}
MTOK = Decimal(1_000_000)


@dataclass(frozen=True)
class Settings:
    api_key: str
    model: str
    cap_usd: Decimal
    prices: Mapping[str, Decimal]  # USD per 1M tokens: input, cache_write, cache_read, output
    upstream: str = "https://api.anthropic.com"


@dataclass(frozen=True)
class Refusal:
    status: int
    reason: str


def refusal(
    method: str,
    path: str,
    model: object,
    allowed_model: str,
    spent: Decimal,
    worst: Decimal,
    cap: Decimal,
) -> Refusal | None:
    """Why this call must NOT be forwarded, or None if it may."""
    if method != "POST" or path not in ALLOWED_PATHS:
        return Refusal(403, f"only model calls are allowed, not {method} {path}")
    if model != allowed_model:
        return Refusal(403, f"only the model {allowed_model} is allowed")
    # 402 and not 429: the SDK retries a 429. Counting tokens costs nothing.
    if path == MESSAGES and spent + worst > cap:
        return Refusal(402, "the cost cap of this run is reached")
    return None


def forward_headers(incoming: Mapping[str, str], api_key: str) -> dict[str, str]:
    """The headers to send to the model API: an allow list, plus the real key."""
    kept = {
        name.lower(): value for name, value in incoming.items() if name.lower() in FORWARD_HEADERS
    }
    return kept | {"x-api-key": api_key}


def price(usage: Mapping[str, int], prices: Mapping[str, Decimal]) -> Decimal:
    total = sum(
        (usage.get(name, 0) * prices.get(key, Decimal(0)) for name, key in USAGE_PRICES.items()),
        Decimal(0),
    )
    return total / MTOK


def worst_case(body: bytes, max_tokens: int, prices: Mapping[str, Decimal]) -> Decimal:
    """Most one call could cost: all input at the dearest input price, all output used."""
    input_price = max(prices.get("input", Decimal(0)), prices.get("cache_write", Decimal(0)))
    return ((len(body) // 4 + 1) * input_price + max_tokens * prices["output"]) / MTOK


class Meter:
    """Reads the token counts from a response while it passes through."""

    def __init__(self, streaming: bool) -> None:
        self.streaming = streaming
        self.usage: dict[str, int] = {}
        self.finished = False
        self._buffer = b""

    def feed(self, chunk: bytes) -> None:
        self._buffer += chunk
        if not self.streaming:
            return
        *lines, self._buffer = self._buffer.split(b"\n")  # the last piece may be half a line
        for line in lines:
            if line.startswith(b"data:"):
                self._event(line[5:])

    def close(self) -> None:
        if not self.streaming:
            self._event(self._buffer)

    def _event(self, raw: bytes) -> None:
        try:
            data = json.loads(raw)
            kind = data.get("type")
            usage = (data.get("message") or data).get("usage") or data.get("usage") or {}
            for name in USAGE_PRICES:
                if isinstance(count := usage.get(name), int):
                    self.usage[name] = max(count, self.usage.get(name, 0))
        except (ValueError, AttributeError):
            return
        # a stream is complete at "message_stop"; a plain answer is complete if it parsed
        self.finished = self.finished or kind == "message_stop" or not self.streaming


@dataclass
class Ledger:
    spent: Decimal = Decimal(0)
    reserved: Decimal = Decimal(0)  # calls still running, counted at their worst case


def log(**fields: object) -> None:
    print(json.dumps({key: str(value) for key, value in fields.items()}), file=sys.stderr)


def error(status: int, reason: str) -> JSONResponse:
    body = {"type": "error", "error": {"type": "gateway_refused", "message": reason}}
    return JSONResponse(body, status_code=status)


def create_app(settings: Settings, transport: httpx2.AsyncBaseTransport | None = None) -> Starlette:
    ledger = Ledger()
    client = httpx2.AsyncClient(transport=transport, timeout=600)  # redirects are not followed

    async def handle(request: Request) -> Response:
        body = b""
        async for part in request.stream():
            body += part
            if len(body) > MAX_BODY:
                return error(413, "request too large")
        path = request.url.path
        try:
            data: Any = json.loads(body or b"{}")
            model, max_tokens = data.get("model"), data.get("max_tokens", 0)
        except (ValueError, AttributeError):
            data, model, max_tokens = None, None, 0
        valid_tokens = isinstance(max_tokens, int) and max_tokens > 0
        worst = Decimal(0)
        if path == MESSAGES and valid_tokens:
            worst = worst_case(body, max_tokens, settings.prices)

        committed = ledger.spent + ledger.reserved
        no = refusal(
            request.method, path, model, settings.model, committed, worst, settings.cap_usd
        )
        if no is None and path == MESSAGES and not valid_tokens:
            no = Refusal(400, "max_tokens is missing")
        if no is not None:
            log(event="refused", path=path, status=no.status, reason=no.reason)
            return error(no.status, no.reason)

        ledger.reserved += worst
        url = httpx2.URL(settings.upstream + path, query=request.url.query.encode())
        try:
            upstream = await client.send(
                client.build_request(
                    "POST",
                    url,
                    content=body,
                    headers=forward_headers(request.headers, settings.api_key),
                ),
                stream=True,
            )
        except httpx2.HTTPError as failed:
            ledger.reserved -= worst
            log(event="upstream_failed", error=type(failed).__name__)
            return error(502, "the model API could not be reached")

        meter = Meter("event-stream" in upstream.headers.get("content-type", ""))

        async def relay() -> AsyncIterator[bytes]:
            try:
                async for chunk in upstream.aiter_bytes():
                    meter.feed(chunk)
                    yield chunk
                meter.close()
            finally:
                await upstream.aclose()
                cost = price(meter.usage, settings.prices)
                if upstream.status_code < 400 and path == MESSAGES and not meter.finished:
                    cost = worst  # we do not know what it cost, so assume the most
                ledger.reserved -= worst
                ledger.spent += cost
                log(
                    event="call",
                    status=upstream.status_code,
                    usd=cost,
                    spent=ledger.spent,
                    **meter.usage,
                )

        back = {k: v for k, v in upstream.headers.items() if k.lower() in BACK_HEADERS}
        return StreamingResponse(relay(), status_code=upstream.status_code, headers=back)

    methods = ["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"]
    return Starlette(routes=[Route("/{path:path}", handle, methods=methods)])


def settings_from_env(env: Mapping[str, str]) -> Settings:
    prices = {key: Decimal(value) for key, value in json.loads(env["GATEWAY_PRICES"]).items()}
    return Settings(
        api_key=env["ANTHROPIC_API_KEY"],
        model=env["GATEWAY_MODEL"],
        cap_usd=Decimal(env["GATEWAY_CAP_USD"]),
        prices=prices,
        upstream=env.get("GATEWAY_UPSTREAM") or "https://api.anthropic.com",
    )


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        create_app(settings_from_env(os.environ)),
        host="0.0.0.0",  # inside its own container, on the internal network
        port=8080,
        log_level="warning",
    )

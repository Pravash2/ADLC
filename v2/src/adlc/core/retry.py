"""Retry for every outside HTTP service: the model, Jira, GitHub, Sentry, Elasticsearch.

It is an httpx *transport*, the layer that actually sends a request (think: an axios adapter),
so one wrapper covers every client and the adapters themselves do not change.

What is safe to repeat matters more than what failed:
- 429 and 529 mean "not processed, try later": always repeated.
- a connection that never opened sent nothing: always repeated.
- a timeout or a 5xx on a POST may have done the work already (a Jira comment, a pull
  request), so it is repeated only for reads, or when the caller says a repeat is harmless.
"""

import asyncio
from collections.abc import Awaitable, Callable

import httpx

RETRIES = 3  # after the first try
BASE_SECONDS = 1.0
MAX_WAIT_SECONDS = 60.0
ALWAYS = {429, 529}
SERVER_ERRORS = {500, 502, 503, 504}
READS = {"GET", "HEAD"}

Sleep = Callable[[float], Awaitable[None]]


def wait_for(attempt: int, response: httpx.Response | None, base: float) -> float:
    """The server's own `retry-after` if it gave one, else 1, 2, 4 seconds."""
    asked = response.headers.get("retry-after", "") if response is not None else ""
    seconds = float(asked) if asked.isdigit() else base * 2**attempt
    return min(seconds, MAX_WAIT_SECONDS)


class RetryTransport(httpx.AsyncBaseTransport):
    def __init__(
        self,
        inner: httpx.AsyncBaseTransport | None = None,
        *,
        retry_posts: bool = False,  # True only where doing a POST twice is harmless
        retries: int = RETRIES,
        base: float = BASE_SECONDS,
        sleep: Sleep = asyncio.sleep,  # tests pass a fake, so nothing really waits
    ) -> None:
        self._inner = inner or httpx.AsyncHTTPTransport()
        self._retry_posts = retry_posts
        self._retries = retries
        self._base = base
        self._sleep = sleep

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        repeatable = self._retry_posts or request.method in READS
        for attempt in range(self._retries):
            try:
                response = await self._inner.handle_async_request(request)
            except (httpx.ConnectError, httpx.ConnectTimeout):
                await self._sleep(wait_for(attempt, None, self._base))
                continue
            except httpx.TransportError:
                if not repeatable:
                    raise
                await self._sleep(wait_for(attempt, None, self._base))
                continue
            status = response.status_code
            if status not in ALWAYS and not (repeatable and status in SERVER_ERRORS):
                return response
            await response.aclose()
            await self._sleep(wait_for(attempt, response, self._base))
        return await self._inner.handle_async_request(request)  # the last try: whatever it gives

    async def aclose(self) -> None:
        await self._inner.aclose()

"""The shared retry transport: what is repeated, what never is."""

from typing import Any

import httpx
import pytest

from adlc.core.retry import RetryTransport


class Server:
    """Answers from a script: a status code, or an exception to raise."""

    def __init__(self, *script: Any) -> None:
        self.script = list(script)
        self.calls = 0
        self.slept: list[float] = []

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.calls += 1
        step = self.script.pop(0)
        if isinstance(step, Exception):
            raise step
        if isinstance(step, tuple):
            return httpx.Response(step[0], headers={"retry-after": step[1]})
        return httpx.Response(step)

    async def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)

    def client(self, **kwargs: Any) -> httpx.AsyncClient:
        transport = RetryTransport(httpx.MockTransport(self.handle), sleep=self.sleep, **kwargs)
        return httpx.AsyncClient(base_url="https://x", transport=transport)


@pytest.mark.parametrize("status", [429, 529])
async def test_busy_is_repeated_even_for_a_post(status: int) -> None:
    server = Server(status, status, 200)
    response = await server.client().post("/", json={})
    assert response.status_code == 200
    assert (server.calls, server.slept) == (3, [1.0, 2.0])


async def test_gives_up_after_three_retries() -> None:
    server = Server(429, 429, 429, 429)
    assert (await server.client().get("/")).status_code == 429
    assert (server.calls, server.slept) == (4, [1.0, 2.0, 4.0])


async def test_the_servers_retry_after_wins_but_is_capped() -> None:
    server = Server((429, "7"), (429, "9999"), 200)
    await server.client().get("/")
    assert server.slept == [7.0, 60.0]


@pytest.mark.parametrize("failure", [500, 503, httpx.ReadTimeout("slow")])
async def test_a_post_that_may_have_worked_is_not_repeated(failure: Any) -> None:
    server = Server(failure, 200)
    if isinstance(failure, Exception):
        with pytest.raises(httpx.ReadTimeout):
            await server.client().post("/")
    else:
        assert (await server.client().post("/")).status_code == failure
    assert server.calls == 1


@pytest.mark.parametrize("failure", [500, 503, httpx.ReadTimeout("slow")])
async def test_reads_and_harmless_posts_are_repeated(failure: Any) -> None:
    for kwargs, method in [({}, "GET"), ({"retry_posts": True}, "POST")]:
        server = Server(failure, 200)
        response = await server.client(**kwargs).request(method, "/")
        assert (response.status_code, server.calls) == (200, 2)


async def test_a_connection_that_never_opened_is_always_repeated() -> None:
    server = Server(httpx.ConnectError("down"), 201)
    assert (await server.client().post("/")).status_code == 201


async def test_other_errors_are_returned_at_once() -> None:
    server = Server(401)
    assert (await server.client(retry_posts=True).post("/")).status_code == 401
    assert server.slept == []

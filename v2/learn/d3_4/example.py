import asyncio

import httpx


def fake_jira(request: httpx.Request) -> httpx.Response:
    print("server saw:", request.method, request.url.path, request.headers["authorization"])
    return httpx.Response(200, json={"key": "SCRUM-1", "fields": {"summary": "crash"}})


async def main() -> None:
    client = httpx.AsyncClient(
        base_url="https://jira.example.com",
        headers={"Authorization": "Bearer my-token"},
        transport=httpx.MockTransport(fake_jira),  # no network: our function answers
    )
    async with client:
        reply = await client.get("/rest/api/2/issue/SCRUM-1")
        reply.raise_for_status()  # a 4xx or 5xx becomes an exception
        print("we got:", reply.json()["fields"]["summary"])


asyncio.run(main())

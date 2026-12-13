"""Tiny example: a gateway keeps the key, the caller never has it. No network needed.

Run: uv run python learn/d7_5/example.py
"""

import asyncio

import httpx2

REAL_KEY = "only-the-gateway-knows-this"


def model_api(request: httpx2.Request) -> httpx2.Response:  # stands in for api.anthropic.com
    return httpx2.Response(200, text=f"model saw key: {request.headers.get('x-api-key')}")


async def gateway(path: str, headers: dict[str, str]) -> str:
    if path != "/v1/messages":
        return f"refused: {path}"
    headers = {"x-api-key": REAL_KEY}  # whatever the caller sent is thrown away
    async with httpx2.AsyncClient(transport=httpx2.MockTransport(model_api)) as client:
        return (await client.post("https://model.example" + path, headers=headers)).text


async def main() -> None:
    print(await gateway("/v1/messages", {"x-api-key": "placeholder-from-the-box"}))
    print(await gateway("/v1/files", {}))


asyncio.run(main())

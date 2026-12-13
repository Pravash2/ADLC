"""Step 7.5: what the gateway lets through, what it adds, and what it counts. No network."""

import json
from decimal import Decimal
from typing import Any

import httpx2
import pytest

from adlc.gateway.app import (
    COUNT_TOKENS,
    MESSAGES,
    Settings,
    create_app,
    forward_headers,
    refusal,
    settings_from_env,
)

MODEL = "claude-sonnet-5-5"
KEY = "real-key-for-tests"
LIST = {"input": "2", "cache_write": "2.5", "cache_read": "0.1", "output": "10"}
PRICES = {name: Decimal(value) for name, value in LIST.items()}
D = Decimal


# --- the rules ------------------------------------------------------------------------------


def why(method: str = "POST", path: str = MESSAGES, model: object = MODEL,
        spent: str = "0", worst: str = "0.1", cap: str = "1") -> int | None:  # fmt: skip
    found = refusal(method, path, model, MODEL, D(spent), D(worst), D(cap))
    return None if found is None else found.status


def test_a_normal_model_call_passes() -> None:
    assert why() is None
    assert why(path=COUNT_TOKENS) is None


@pytest.mark.parametrize("path", ["/v1/files", "/", "/v1/messages/batches", "/v1/messagesx"])
def test_any_other_path_is_refused(path: str) -> None:
    assert why(path=path) == 403


@pytest.mark.parametrize("method", ["GET", "DELETE", "PUT"])
def test_only_post(method: str) -> None:
    assert why(method=method) == 403


@pytest.mark.parametrize("model", ["claude-opus-5-5", MODEL + "-x", "", None, 5])
def test_only_the_one_model(model: object) -> None:
    assert why(model=model) == 403


def test_the_cap_counts_what_this_call_could_cost() -> None:
    assert why(spent="0.9", worst="0.1") is None  # exactly the cap is allowed
    assert why(spent="0.9", worst="0.11") == 402
    assert why(spent="1.2", worst="0") == 402


def test_counting_tokens_is_not_stopped_by_the_cap() -> None:
    assert why(path=COUNT_TOKENS, spent="5") is None


def test_the_path_rule_comes_before_the_money_rule() -> None:
    assert why(path="/v1/files", spent="5") == 403


def test_the_key_is_added_and_the_boxes_credentials_are_dropped() -> None:
    incoming = {
        "Content-Type": "application/json",
        "anthropic-version": "2023-06-01",
        "ANTHROPIC-BETA": "x",
        "accept": "text/event-stream",
        "x-api-key": "placeholder",
        "Authorization": "Bearer placeholder",
        "cookie": "a=b",
        "host": "adlc-gateway:8080",
        "x-forwarded-for": "1.2.3.4",
    }
    assert forward_headers(incoming, KEY) == {
        "content-type": "application/json",
        "anthropic-version": "2023-06-01",
        "anthropic-beta": "x",
        "accept": "text/event-stream",
        "x-api-key": KEY,
    }


# --- the app, with a pretend model API --------------------------------------------------------

USAGE = {"input_tokens": 1000, "output_tokens": 500}  # 0.002 + 0.005 = 0.007 dollars
ONE_CALL = D("0.007")


class FakeModel:
    def __init__(self, response: Any = None) -> None:
        self.seen: list[httpx2.Request] = []
        self.response = response

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.seen.append(request)
        if self.response is not None:
            return self.response(request)
        return httpx2.Response(200, json={"type": "message", "usage": USAGE})


def client(model: FakeModel, cap: str = "1") -> httpx2.AsyncClient:
    app = create_app(
        Settings(KEY, MODEL, D(cap), PRICES, "https://model.example"), httpx2.MockTransport(model)
    )
    return httpx2.AsyncClient(transport=httpx2.ASGITransport(app=app), base_url="http://gateway")


def call(**extra: Any) -> dict[str, Any]:
    return {"model": MODEL, "max_tokens": 100, "messages": []} | extra


def logged(capsys: pytest.CaptureFixture[str]) -> list[dict[str, str]]:
    return [json.loads(line) for line in capsys.readouterr().err.splitlines()]


async def test_a_call_is_forwarded_with_the_real_key(capsys: pytest.CaptureFixture[str]) -> None:
    model = FakeModel()
    async with client(model) as http:
        answer = await http.post(
            MESSAGES + "?beta=true", json=call(), headers={"x-api-key": "placeholder"}
        )
    assert answer.status_code == 200 and answer.json()["usage"] == USAGE
    [sent] = model.seen
    assert str(sent.url) == "https://model.example/v1/messages?beta=true"
    assert sent.headers["x-api-key"] == KEY
    [line] = logged(capsys)
    assert D(line["usd"]) == ONE_CALL and KEY not in str(line)


async def test_a_refused_call_never_reaches_the_model() -> None:
    model = FakeModel()
    async with client(model) as http:
        assert (await http.get("/v1/files")).status_code == 403
        assert (await http.post(MESSAGES, json=call(model="other"))).status_code == 403
        assert (await http.post(MESSAGES, content=b"not json")).status_code == 403
        assert (await http.post(MESSAGES, json=call(max_tokens=0))).status_code == 400
    assert model.seen == []


async def test_spending_adds_up_until_the_cap_stops_it() -> None:
    model = FakeModel()
    async with client(model, cap="0.016") as http:  # worst case of one call is about 0.001
        codes = [(await http.post(MESSAGES, json=call())).status_code for _ in range(4)]
    assert codes == [200, 200, 200, 402]
    assert len(model.seen) == 3


def stream(*events: dict[str, Any]) -> Any:
    text = "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events)
    return lambda request: httpx2.Response(
        200, text=text, headers={"content-type": "text/event-stream"}
    )


START = {"type": "message_start", "message": {"usage": {"input_tokens": 1000, "output_tokens": 1}}}
DELTA = {"type": "message_delta", "usage": {"output_tokens": 500}}
STOP = {"type": "message_stop"}


async def test_a_streamed_answer_is_passed_on_and_counted(
    capsys: pytest.CaptureFixture[str],
) -> None:
    async with client(FakeModel(stream(START, DELTA, STOP))) as http:
        answer = await http.post(MESSAGES, json=call(stream=True))
    assert "message_stop" in answer.text
    assert D(logged(capsys)[0]["usd"]) == ONE_CALL


async def test_a_stream_that_is_cut_is_charged_at_the_worst_case(
    capsys: pytest.CaptureFixture[str],
) -> None:
    async with client(FakeModel(stream(START))) as http:
        await http.post(MESSAGES, json=call(max_tokens=10_000, stream=True))
    assert D(logged(capsys)[0]["usd"]) > D("0.1")


async def test_an_error_from_the_model_costs_nothing(capsys: pytest.CaptureFixture[str]) -> None:
    model = FakeModel(lambda request: httpx2.Response(529, json={"type": "error"}))
    async with client(model) as http:
        assert (await http.post(MESSAGES, json=call())).status_code == 529
    assert D(logged(capsys)[0]["spent"]) == 0


async def test_an_unreachable_model_gives_502_and_keeps_no_money_reserved() -> None:
    def down(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError("no route")

    async with client(FakeModel(down), cap="0.0015") as http:
        codes = [(await http.post(MESSAGES, json=call())).status_code for _ in range(3)]
    assert codes == [502, 502, 502]


def test_settings_come_from_the_environment() -> None:
    env = {
        "ANTHROPIC_API_KEY": KEY,
        "GATEWAY_MODEL": MODEL,
        "GATEWAY_CAP_USD": "1.40",
        "GATEWAY_PRICES": json.dumps({"input": "2", "output": "10"}),
        "GATEWAY_UPSTREAM": "",
    }
    found = settings_from_env(env)
    assert found.cap_usd == D("1.40") and found.upstream == "https://api.anthropic.com"

"""The model's final answer must be a valid RootCause. Check it, and ask once more if not.

A model sometimes wraps its JSON in a markdown fence, forgets a field, or writes "very high"
where only low, medium or high are allowed. We do not guess what it meant. We parse strictly,
tell the model exactly what was wrong, and allow ONE retry. A second failure ends the stage.
"""

import json
from collections.abc import Awaitable, Callable

from pydantic import ValidationError

from adlc.core.models import RootCause

MAX_ERROR_CHARS = 500  # the error is sent back to the model: keep it short


class RcaParseError(ValueError):
    """The answer is not a valid RootCause. The message is written for the model to read."""


def retry_prompt(error: str) -> str:
    """The message that asks the model to fix its answer."""
    return (
        f"Your last answer was not a valid root cause: {error}\n"
        "Reply again with ONLY the corrected JSON object, with no other text."
    )


def parse_rca(text: str) -> RootCause:
    """The answer text as a RootCause, or RcaParseError.

    The answer is a JSON object. A markdown fence around it (a first line that starts with three
    backticks, and a last line that is three backticks) is allowed and removed first.
    Error messages (they go back to the model):
      - not JSON at all              -> 'not valid JSON: ' + the parser's .msg, for example
                                        'not valid JSON: Expecting value'
      - JSON but not an object       -> 'the answer must be one JSON object'
      - an object that does not fit  -> 'does not match the schema: ' then up to 5 problems
        like 'fix_plan: Field required' joined by '; ', the whole message cut to
        MAX_ERROR_CHARS characters.

    # TODO(pravash): write it. Strip the text and the optional fence, json.loads, check it is a
    #   dict, then RootCause.model_validate.
    #   — hint: text.splitlines(), lines[0].startswith("```"), lines[-1].strip() == "```";
    #     json.JSONDecodeError has .msg; ValidationError.errors() gives dicts with "loc" (a
    #     tuple of names) and "msg"; ".".join(str(part) for part in error["loc"]).
    #     Imports to add: json, and ValidationError from pydantic.
    """
    body = text.strip()
    lines = body.splitlines()
    if lines and lines[0].startswith("```"):
        lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        body = "\n".join(lines)
    try:
        data = json.loads(body)
    except json.JSONDecodeError as exc:
        raise RcaParseError(f"not valid JSON: {exc.msg}") from None
    if not isinstance(data, dict):
        raise RcaParseError("the answer must be one JSON object")
    try:
        return RootCause.model_validate(data)
    except ValidationError as exc:
        problems = [f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in exc.errors()[:5]]
        message = "does not match the schema: " + "; ".join(problems)
        raise RcaParseError(message[:MAX_ERROR_CHARS]) from None


async def validated_rca(text: str, retry: Callable[[str], Awaitable[str]]) -> RootCause | None:
    """The RootCause in `text`; if it is not valid, ask ONCE for a corrected answer.

    `retry` takes the message to send to the model (retry_prompt(...)) and returns the model's
    new answer text. It is called at most once. None if the second answer is not valid either.
    An error raised by `retry` itself (a budget stop, say) is not caught here.

    # TODO(pravash): write it.
    #   — hint: try / except RcaParseError twice; use retry_prompt(str(error)) as the message
    """
    try:
        return parse_rca(text)
    except RcaParseError as error:
        again = await retry(retry_prompt(str(error)))
    try:
        return parse_rca(again)
    except RcaParseError:
        return None

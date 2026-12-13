"""Context layout and compaction (L1) for the root-cause agent.

One model call is laid out in a fixed order, most stable first, so a provider can cache the front:

    system prompt + tool schemas     (never change during a run; cache 1 hour)
    evidence pack                    (fixed for the run; cache 5 minutes)  <- cache_point here
    agent turns                      (grow every step)

The evidence pack is the message with `cache_point=True`. Nothing before it is ever edited, so
the cached prefix is byte-identical between steps. Compaction only touches the turns after it.

Two limits: a call may never be longer than MAX_CONTEXT_TOKENS (the loop stops instead), and
once the turns pass COMPACT_AT_TOKENS, older tool results shrink to two-line summaries.
Token counts here are the rough 4-characters-a-token guess; real counts come from the provider.
"""

import json
from typing import Any

from adlc.core.cost import estimate_tokens
from adlc.core.models import EvidencePack
from adlc.llm.types import Message, ToolCall
from adlc.privacy.safe import safe_for_model

MAX_CONTEXT_TOKENS = 80_000  # one call, all of it
COMPACT_AT_TOKENS = 60_000  # turns only (the pack and system prompt are not counted)
MAX_OUTPUT_TOKENS = 4_096  # most the model may write in one call
KEEP_RECENT = 4  # the newest tool results stay whole when compacting (file contents excepted)
COMPACTED = "[compacted] "  # every summary starts with this, so it is never summarized twice
MAX_ARGS_CHARS = 120


def pack_messages(pack: EvidencePack, question: str, nonce: str | None = None) -> list[Message]:
    """The start of the conversation: the evidence pack (the cache point), then the question.

    The pack is outsider text (logs, code, commit messages): redacted and wrapped, as always.
    Build this once per run and keep the same objects, so every step sends the same bytes.
    """
    body = safe_for_model(pack.model_dump(mode="json"), nonce)
    return [
        Message(role="user", content=body, cache_point=True),
        Message(role="user", content=question),
    ]


def message_chars(message: Message) -> int:
    calls = sum(len(json.dumps(c.arguments)) + len(c.name) for c in message.tool_calls)
    return len(message.content) + calls


def turns_start(messages: list[Message]) -> int:
    """Index of the first agent turn: just after the last cache point (0 if there is none)."""
    marks = [i for i, m in enumerate(messages) if m.cache_point]
    return marks[-1] + 1 if marks else 0


def turn_tokens(messages: list[Message]) -> int:
    """Rough tokens in the agent turns (everything after the cache point)."""
    return estimate_tokens(sum(message_chars(m) for m in messages[turns_start(messages) :]))


def summarize(output: Message, call: ToolCall | None) -> str:
    """Two lines that say what was called and how much came back, never the content itself."""
    name = call.name if call else "tool"
    args = ", ".join(f"{k}={v!r}" for k, v in (call.arguments if call else {}).items())
    if len(args) > MAX_ARGS_CHARS:
        args = args[:MAX_ARGS_CHARS] + "..."
    size = f"{len(output.content)} chars, {output.content.count(chr(10)) + 1} lines"
    again = (
        "file contents are not kept; read it again if you need it"
        if name == "read_file"
        else ("the output is not kept; call the tool again if you need it")
    )
    return f"{COMPACTED}{name}({args}) returned {size}.\n{again}."


def compact(
    messages: list[Message],
    *,
    trigger: int = COMPACT_AT_TOKENS,
    keep_recent: int = KEEP_RECENT,
) -> list[Message]:
    """The messages with older tool results shrunk, once the turns are past `trigger` tokens.

    Below the trigger, nothing changes. Above it, every tool result becomes a two-line summary,
    except the newest `keep_recent` results, which stay whole. A `read_file` result is always
    summarized: file contents are never kept in history, the model reads the file again.
    Messages before the cache point are never touched. Returns a new list (never edits the input
    messages), and doing it twice gives the same result.
    """
    if turn_tokens(messages) < trigger:
        return list(messages)
    start = turns_start(messages)
    calls: dict[str, ToolCall] = {
        c.id: c for m in messages[start:] if m.role == "assistant" for c in m.tool_calls
    }
    tool_positions = [i for i in range(start, len(messages)) if messages[i].role == "tool"]
    recent = set(tool_positions[-keep_recent:]) if keep_recent > 0 else set()
    out = list(messages[:start])
    for i in range(start, len(messages)):
        m = messages[i]
        call = calls.get(m.tool_call_id)
        is_file = call is not None and call.name == "read_file"
        if (
            m.role == "tool"
            and not m.content.startswith(COMPACTED)
            and (i not in recent or is_file)
        ):
            out.append(m.model_copy(update={"content": summarize(m, call)}))
        else:
            out.append(m)
    if out != messages:  # history was edited: the model's old thinking no longer matches it
        out = [without_thinking(m) for m in out]
    return out


def without_thinking(message: Message) -> Message:
    """A model's thinking replayed after something before it changed is rejected (Claude) or
    ignored (OpenAI), so it is dropped."""
    thinking = ("thinking", "redacted_thinking", "reasoning")
    kept = [b for b in message.provider_blocks if b.get("type") not in thinking]
    if len(kept) == len(message.provider_blocks):
        return message
    return message.model_copy(update={"provider_blocks": kept})


def describe_context(system: str, messages: list[Message], tools_chars: int) -> dict[str, Any]:
    """Sizes for a log line or a test: how big each layer of the next call is."""
    start = turns_start(messages)
    return {
        "system_and_tools_chars": len(system) + tools_chars,
        "pack_chars": sum(message_chars(m) for m in messages[:start]),
        "turn_chars": sum(message_chars(m) for m in messages[start:]),
    }

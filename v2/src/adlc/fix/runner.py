"""One Agent SDK session. Runs INSIDE the box: `python -m adlc.fix.runner` with a job on stdin.

Its last line of output is `ADLC_RESULT {json}`. The host treats it as a report, not as proof:
code the agent wrote runs in this box, so the host checks the diff and the tests itself.
"""

import asyncio
import json
import sys
from typing import Any

from claude_agent_sdk import (  # type: ignore[import-not-found]
    AssistantMessage,
    ClaudeAgentOptions,
    ResultMessage,
    ToolUseBlock,
    query,
)

from adlc.fix.box import tool_options
from adlc.fix.tools import Catalog

RESULT = "ADLC_RESULT "
PLACEHOLDER_KEY = "placeholder-the-gateway-has-the-real-one"


def options(job: dict[str, Any]) -> Any:
    model = job["model"]
    catalog = Catalog(
        tuple(job["test_command"]),
        tuple(job["lint_command"]),
        tuple(job["network_tests"]),
        job.get("toolchain", "python"),
    )
    env = {
        "ANTHROPIC_BASE_URL": job["base_url"],
        "ANTHROPIC_API_KEY": PLACEHOLDER_KEY,
        # one model only: the small "background" model too, or the gateway refuses it
        "ANTHROPIC_SMALL_FAST_MODEL": model,
        "ANTHROPIC_DEFAULT_HAIKU_MODEL": model,
        "CLAUDE_CODE_MAX_OUTPUT_TOKENS": str(job["max_tokens"]),
        "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
    }
    return ClaudeAgentOptions(
        model=model,
        system_prompt=job["system"],
        max_turns=job["max_turns"],
        env=env,
        **tool_options(catalog),
    )


async def run(job: dict[str, Any]) -> dict[str, Any]:
    report: dict[str, Any] = {"stopped": "error", "turns": 0, "note": "", "steps": []}
    try:
        async for message in query(prompt=job["prompt"], options=options(job)):
            if isinstance(message, AssistantMessage):
                for block in message.content:
                    if isinstance(block, ToolUseBlock):
                        target = block.input.get("file_path") or block.input.get("files") or ""
                        report["steps"].append(f"{block.name} {target}"[:200])
            if isinstance(message, ResultMessage):
                report["turns"] = message.num_turns
                report["note"] = (message.result or "")[:1000]
                if message.subtype == "error_max_turns":
                    report["stopped"] = "max_steps"
                elif not message.is_error:
                    report["stopped"] = "done"
    except Exception as error:  # the SDK raises after some failed runs: keep what we know
        report["note"] = report["note"] or f"{type(error).__name__}: {error}"[:500]
    return report


if __name__ == "__main__":
    print(RESULT + json.dumps(asyncio.run(run(json.load(sys.stdin)))))

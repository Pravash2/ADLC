"""Plugs the rules of fix/tools.py into the Claude Agent SDK. Runs only inside the box.

The SDK is installed in the sandbox image, not on the host, hence the ignored imports.
"""

import asyncio
from collections.abc import Callable
from pathlib import Path
from typing import Any

from claude_agent_sdk import (  # type: ignore[import-not-found]
    HookMatcher,
    create_sdk_mcp_server,
    tool,
)

from adlc.fix.tools import (
    FILE_TOOLS,
    OWN_TOOLS,
    SERVER,
    WORKDIR,
    Catalog,
    Outcome,
    run_lint,
    run_tests,
    tool_refusal,
)

FILES_SCHEMA = {
    "type": "object",
    "properties": {"files": {"type": "array", "items": {"type": "string"}}},
    "required": ["files"],
}


def tool_options(catalog: Catalog, root: Path = WORKDIR) -> dict[str, Any]:
    """The tool part of ClaudeAgentOptions. Step 7.7 adds the model, prompt and limits."""

    async def guard(data: dict[str, Any], tool_use_id: str | None, context: Any) -> dict[str, Any]:
        # A PreToolUse hook sees EVERY call; `can_use_tool` would skip pre-approved ones.
        reason = tool_refusal(data["tool_name"], data["tool_input"], root)
        if reason is None:
            return {}
        return {
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": reason,
            }
        }

    def own(name: str, description: str, run: Callable[..., Outcome]) -> Any:
        # `@tool` is a decorator: it wraps the function into an SDK tool.
        @tool(name, description, FILES_SCHEMA)  # type: ignore[untyped-decorator]
        async def handler(args: dict[str, Any]) -> dict[str, Any]:
            outcome = await asyncio.to_thread(run, args.get("files", []), catalog, root)
            return {
                "content": [{"type": "text", "text": outcome.text}],
                "is_error": not outcome.ok,
            }

        return handler

    server = create_sdk_mcp_server(
        name=SERVER,
        tools=[
            own("run_tests", "Run the tests that belong to these files.", run_tests),
            own("run_lint", "Lint these files.", run_lint),
        ],
    )
    return {
        "tools": list(FILE_TOOLS),  # the only built-in tools that exist
        "allowed_tools": [*FILE_TOOLS, *OWN_TOOLS],  # run without asking
        "disallowed_tools": ["Bash", "WebFetch", "WebSearch"],
        "permission_mode": "dontAsk",  # anything else is refused, nobody is there to ask
        "mcp_servers": {SERVER: server},
        "strict_mcp_config": True,
        "setting_sources": [],  # the repo's own .claude/ settings and hooks are NOT loaded
        "hooks": {"PreToolUse": [HookMatcher(hooks=[guard])]},
        "cwd": str(root),
    }

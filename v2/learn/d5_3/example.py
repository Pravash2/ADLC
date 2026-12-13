"""Start Serena (an MCP server) on a copy of the demo repo, list its tools, ask for symbols.
Run: uv run python learn/d5_3/example.py   (the first run downloads the language server)"""

import asyncio
import shutil
import sys
import tempfile
from pathlib import Path

from mcp import Client, StdioServerParameters

DEMO = Path(__file__).resolve().parent / "repo_template"


async def main() -> None:
    project = Path(tempfile.mkdtemp()) / "repo"
    shutil.copytree(DEMO, project)
    params = StdioServerParameters(
        command="uvx",
        args=["--from", "serena-agent", "serena", "start-mcp-server", "--project", str(project),
              "--context", sys.argv[1] if len(sys.argv) > 1 else "agent",
              "--agent-interface", "tools", "--mode", "planning", "--mode", "no-onboarding", "--mode", "no-memories",
              "--enable-web-dashboard", "false", "--open-web-dashboard", "false"],
    )  # fmt: skip
    async with Client(params) as client:  # starts the process; leaving the block stops it
        tools = await client.list_tools()
        wanted = {"find_symbol", "find_referencing_symbols"}
        for t in tools.tools:
            if t.name in wanted:
                print("SCHEMA", t.name, t.input_schema)
        found = await client.call_tool("find_symbol", {"name_path_pattern": "check_coverage"})
        print("find_symbol:", found.structured_content or found.content)
        refs = await client.call_tool(
            "find_referencing_symbols",
            {"name_path": "check_coverage", "relative_path": "legal_demo/coverage.py"},
        )
        print("REFS", refs.is_error, refs.structured_content or refs.content)


asyncio.run(main())

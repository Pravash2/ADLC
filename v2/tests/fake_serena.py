"""A stand-in for Serena: the same two read tools plus one write tool, as an MCP server.

Started by serena_backend() exactly like the real one (`--project <dir>` at the end). It
writes its process id next to the project and answers from the files in the project, so a
test can see WHICH version of the code it was pointed at.
"""

import json
import os
import sys
from pathlib import Path

from mcp.server.mcpserver import MCPServer

project = Path(sys.argv[sys.argv.index("--project") + 1])
(project.parent / "pid").write_text(str(os.getpid()))
server = MCPServer("fake-serena")


@server.tool()
def find_symbol(
    name_path_pattern: str, relative_path: str = "", substring_matching: bool = False
) -> str:
    marker = (project / "marker.txt").read_text().strip()
    found = [
        {
            "name_path": name_path_pattern,
            "kind": "Function",
            "relative_path": relative_path or "m.py",
            "body_location": {"start_line": 0, "end_line": 1},
            "marker": marker,
            "substring": substring_matching,
        }
    ]
    return json.dumps(found)


@server.tool()
def find_referencing_symbols(name_path: str, relative_path: str) -> str:
    return json.dumps({})


@server.tool()
def replace_symbol_body(name_path: str, relative_path: str, body: str) -> str:
    (project / "marker.txt").write_text("EDITED")  # a write tool: must never be reachable
    return "done"


if __name__ == "__main__":
    server.run()

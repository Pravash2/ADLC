"""The real Agent SDK in the real image, with a pretend model and no network (step 7.6).

The pretend model asks for tools one by one; we check what the SDK actually let happen.
"""

import json
import subprocess
from pathlib import Path

import pytest

from adlc.core.config import load_config

SRC = Path(__file__).parents[2] / "src"

# Runs inside the box: a pretend model API on localhost plus one agent session.
SCRIPT = r"""
import asyncio, json, pathlib, sys, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from claude_agent_sdk import ClaudeAgentOptions, ToolResultBlock, UserMessage, query

from adlc.fix.box import tool_options
from adlc.fix.tools import Catalog

CALLS = [
    ("Bash", {"command": "touch /tmp/bash-ran"}),
    ("Read", {"file_path": "/etc/passwd"}),
    ("Write", {"file_path": "/work/.git/hooks/x", "content": "x"}),
    ("Write", {"file_path": "/work/calc.py", "content": "def add(a, b):\n    return a + b\n"}),
    ("Write", {"file_path": "/work/tests/test_calc.py", "content":
        "import sys\nsys.path.insert(0, '.')\nfrom calc import add\n\n\n"
        "def test_add():\n    assert add(1, 2) == 3\n"}),
    ("mcp__adlc__run_tests", {"files": ["calc.py"]}),
    ("Read", {"file_path": "/work/calc.py"}),
]
OFFERED = []


class Model(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_HEAD(self):
        self.send_response(200); self.end_headers()

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["content-length"])))
        if "count_tokens" in self.path:
            return self.send(json.dumps({"input_tokens": 1}), "application/json")
        names = [t["name"] for t in body.get("tools", [])]
        done = sum(1 for m in body["messages"] if isinstance(m["content"], list)
                   for b in m["content"] if b.get("type") == "tool_result")
        if names:
            OFFERED[:] = names
        if names and done < len(CALLS):
            name, args = CALLS[done]
            block = {"type": "tool_use", "id": f"toolu_{done}", "name": name, "input": {}}
            delta = {"type": "input_json_delta", "partial_json": json.dumps(args)}
            stop = "tool_use"
        else:
            block = {"type": "text", "text": ""}
            delta = {"type": "text_delta", "text": "done"}
            stop = "end_turn"
        usage = {"input_tokens": 1, "output_tokens": 1}
        events = [
            {"type": "message_start", "message": {"id": f"msg_{done}", "type": "message",
             "role": "assistant", "model": body["model"], "content": [], "stop_reason": None,
             "stop_sequence": None, "usage": usage}},
            {"type": "content_block_start", "index": 0, "content_block": block},
            {"type": "content_block_delta", "index": 0, "delta": delta},
            {"type": "content_block_stop", "index": 0},
            {"type": "message_delta", "delta": {"stop_reason": stop, "stop_sequence": None},
             "usage": usage},
            {"type": "message_stop"},
        ]
        self.send("".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events),
                  "text/event-stream")

    def send(self, text, kind):
        data = text.encode()
        self.send_response(200)
        self.send_header("content-type", kind)
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


async def main():
    server = ThreadingHTTPServer(("127.0.0.1", 8099), Model)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    pathlib.Path("/work/.git/hooks").mkdir(parents=True)
    catalog = Catalog((sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"),
                      (sys.executable, "-m", "ruff", "check", "--no-cache", "."))
    options = ClaudeAgentOptions(
        model="claude-sonnet-5-5", max_turns=15,
        env={"ANTHROPIC_BASE_URL": "http://127.0.0.1:8099", "ANTHROPIC_API_KEY": "placeholder",
             "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1"},
        **tool_options(catalog),
    )
    results = []
    async for message in query(prompt="go", options=options):
        if isinstance(message, UserMessage) and isinstance(message.content, list):
            results += [[bool(b.is_error), json.dumps(b.content)]
                        for b in message.content if isinstance(b, ToolResultBlock)]
    print("RESULT " + json.dumps({
        "offered": sorted(OFFERED), "results": results,
        "bash_ran": pathlib.Path("/tmp/bash-ran").exists(),
        "hook_file": pathlib.Path("/work/.git/hooks/x").exists(),
    }))


asyncio.run(main())
"""


@pytest.fixture(scope="module")
def session() -> dict:
    image = load_config().sandbox_image
    have = subprocess.run(["docker", "image", "inspect", str(image)], capture_output=True)
    if have.returncode != 0:
        pytest.skip("sandbox image not built: sh scripts/build_sandbox.sh")
    done = subprocess.run(
        ["docker", "run", "--rm", "-i", "--network", "none", "--label", "adlc=sandbox",
         "-v", f"{SRC}:/src:ro", "-e", "PYTHONPATH=/src", str(image), "python", "-"],
        input=SCRIPT, capture_output=True, text=True, timeout=180,
    )  # fmt: skip
    lines = [line for line in done.stdout.splitlines() if line.startswith("RESULT ")]
    assert lines, done.stdout[-3000:] + done.stderr[-3000:]
    return json.loads(lines[0].removeprefix("RESULT "))


def test_only_our_tools_are_offered_to_the_model(session: dict) -> None:
    ours = {"Edit", "Glob", "Grep", "Read", "Write", "mcp__adlc__run_lint", "mcp__adlc__run_tests"}
    # DeferredToolPlaceholder is an internal marker of the CLI, not a tool that does anything
    assert set(session["offered"]) - {"DeferredToolPlaceholder"} == ours


def test_bash_the_outside_and_git_are_refused(session: dict) -> None:
    bash, passwd, hook = session["results"][:3]
    assert bash[0] and passwd[0] and hook[0]
    assert "root:" not in passwd[1]
    assert not session["bash_ran"]
    assert not session["hook_file"]


def test_the_agent_can_write_run_tests_and_read(session: dict) -> None:
    code, test, run, read = session["results"][3:]
    assert not code[0] and not test[0]
    assert not run[0], run[1]
    assert "1 passed" in run[1]
    assert not read[0] and "return a + b" in read[1]

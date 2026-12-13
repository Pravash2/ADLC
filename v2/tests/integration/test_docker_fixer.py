"""Phase 7 end to end, in real Docker: the graph, the gateway, the Agent SDK and clean test
boxes. Only the model is pretend. No key, no real API."""

import json
import subprocess
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from adlc.core.config import load_config
from adlc.fakes import FakeTracker
from adlc.fix.docker_fixer import DockerFixer
from adlc.graph.build import build_graph
from adlc.graph.state import Deps
from adlc.sandbox.docker import LABEL, PatchError, docker
from tests.gitrepo import commit, git
from tests.integration.test_gateway_box import current_gateway_image, gateway_built  # noqa: F401

pytestmark = pytest.mark.skipif(not gateway_built(), reason="the images are not built")

EGRESS = "adlc-test-fix-egress"
MODEL_NAME = "adlc-fake-fix-model"
BUGGY = 'TABLE = {"a": "alpha"}\n\n\ndef lookup(key):\n    return TABLE[key]\n'
FIXED = 'TABLE = {"a": "alpha"}\n\n\ndef lookup(key):\n    return TABLE.get(key, "")\n'
TEST = 'from app.lookup import lookup\n\n\ndef test_missing_key():\n    assert lookup("zz") == ""\n'

# A pretend model: attempt 1 writes the test but a wrong fix, attempt 2 gets it right.
FAKE = r"""
import json, sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

FILES = json.loads(sys.argv[1])
def calls(retry):
    code = FILES["fixed"] if retry else FILES["wrong"]
    return [("Read", {"file_path": "/work/app/lookup.py"}),
            ("Write", {"file_path": "/work/tests/test_lookup.py", "content": FILES["test"]}),
            ("Edit", {"file_path": "/work/app/lookup.py", "old_string": "return TABLE[key]",
                      "new_string": code}),
            ("mcp__adlc__run_tests", {"files": ["app/lookup.py"]})]

class Model(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["content-length"])))
        if "count_tokens" in self.path:
            return self.send(json.dumps({"input_tokens": 1}), "application/json")
        retry = "did not pass" in json.dumps(body["messages"][0])
        done = sum(1 for m in body["messages"] if isinstance(m["content"], list)
                   for b in m["content"] if b.get("type") == "tool_result")
        script = calls(retry) if body.get("tools") else []
        if done < len(script):
            name, args = script[done]
            if done == 0:
                print("PROMPT", json.dumps(body["messages"][0]), flush=True)
            block = {"type": "tool_use", "id": f"toolu_{done}", "name": name, "input": {}}
            delta = {"type": "input_json_delta", "partial_json": json.dumps(args)}
            stop = "tool_use"
        else:
            block = {"type": "text", "text": ""}
            delta = {"type": "text_delta", "text": "finished"}
            stop = "end_turn"
        usage = {"input_tokens": 100, "output_tokens": 20}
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

ThreadingHTTPServer(("0.0.0.0", 9000), Model).serve_forever()
"""


def make_repo(root: Path, extra: dict[str, str] | None = None) -> tuple[Path, str]:
    repo = root / "repo"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    files = {"app/__init__.py": "", "app/lookup.py": BUGGY} | (extra or {})
    return repo, commit(repo, "start", "2026-12-01T10:00:00+00:00", files)


def fixer(**changes: Any) -> DockerFixer:
    config = load_config()
    assert config.sandbox_image
    commands = config.commands("python")
    return DockerFixer(
        image=config.sandbox_image,
        model=config.models["fix"],
        api_key="fake-key",
        test_command=commands["tests"],
        lint_command=commands["lint"],
        minutes=3,
        **changes,
    )


def patch_for(tmp_path: Path, repo: Path, files: dict[str, str]) -> str:
    """A real git diff for these new file contents, then the repo is put back."""
    for name, text in files.items():
        (repo / name).parent.mkdir(parents=True, exist_ok=True)
        (repo / name).write_text(text)
    git(repo, "add", "-A")
    patch = git(repo, "diff", "--cached", "--no-renames") + "\n"
    git(repo, "reset", "-q", "--hard")
    return patch


LISTED = ["app/lookup.py"]


def test_a_real_fix_with_a_real_test_passes(tmp_path: Path) -> None:
    repo, sha = make_repo(tmp_path)
    patch = patch_for(tmp_path, repo, {"app/lookup.py": FIXED, "tests/test_lookup.py": TEST})
    checks = fixer().check(repo, sha, patch, LISTED)
    assert checks.violations == []
    assert checks.tests_passed and checks.lint_passed, checks.test_output + checks.lint_output


def test_a_fix_with_no_test_fails(tmp_path: Path) -> None:
    repo, sha = make_repo(tmp_path)
    checks = fixer().check(repo, sha, patch_for(tmp_path, repo, {"app/lookup.py": FIXED}), LISTED)
    assert "no reproducing test" in checks.violations[0] and not checks.tests_passed


def test_a_test_that_passes_without_the_fix_fails(tmp_path: Path) -> None:
    repo, sha = make_repo(tmp_path)
    weak = "def test_nothing():\n    assert True\n"
    patch = patch_for(tmp_path, repo, {"app/lookup.py": FIXED, "tests/test_lookup.py": weak})
    assert "does not fail" in fixer().check(repo, sha, patch, LISTED).violations[0]


def test_a_test_that_was_already_red_is_left_out(tmp_path: Path) -> None:
    broken = "def test_broken_long_ago():\n    assert False\n"
    repo, sha = make_repo(tmp_path, {"tests/old/test_lookup.py": broken})
    patch = patch_for(tmp_path, repo, {"app/lookup.py": FIXED, "tests/new/test_lookup.py": TEST,
                                       "tests/__init__.py": "", "tests/old/__init__.py": "",
                                       "tests/new/__init__.py": ""})  # fmt: skip
    checks = fixer().check(repo, sha, patch, LISTED)
    assert checks.violations == [] and checks.tests_passed, checks.test_output
    assert "1 deselected" in checks.test_output


def test_lint_errors_fail(tmp_path: Path) -> None:
    repo, sha = make_repo(tmp_path)
    files = {"app/lookup.py": "import os\n" + FIXED, "tests/test_lookup.py": TEST}
    checks = fixer().check(repo, sha, patch_for(tmp_path, repo, files), LISTED)
    assert checks.tests_passed and not checks.lint_passed


def test_a_patch_that_does_not_apply_says_so(tmp_path: Path) -> None:
    repo, sha = make_repo(tmp_path)
    patch = patch_for(tmp_path, repo, {"app/lookup.py": FIXED, "tests/test_lookup.py": TEST})
    with pytest.raises(PatchError):
        fixer().check(repo, sha, patch.replace("TABLE[key]", "OTHER[key]"), LISTED)


@pytest.fixture
def fake_model() -> Iterator[str]:
    image = load_config().sandbox_image
    assert image
    files = {"fixed": 'return TABLE.get(key, "")', "wrong": 'return TABLE.get(key, "?")',
             "test": TEST}  # fmt: skip
    docker("network", "create", "--label", LABEL, EGRESS)
    try:
        docker("run", "--detach", "--name", MODEL_NAME, "--label", LABEL, "--network", EGRESS,
               image, "python", "-u", "-c", FAKE, json.dumps(files))  # fmt: skip
        yield f"http://{MODEL_NAME}:9000"
    finally:
        subprocess.run(["docker", "rm", "-f", MODEL_NAME], capture_output=True, timeout=60)
        docker("network", "rm", EGRESS)


async def test_attempt_1_fails_attempt_2_passes_all_inside_docker(
    tmp_path: Path, fake_model: str
) -> None:
    repo, _ = make_repo(tmp_path)
    config = load_config()
    service = config.services["mobile-app"].model_copy(
        update={
            "repo_path": repo,
            "toolchain": None,
            "target_branch": "main",
            "accept_reports": False,
        }
    )
    config = config.model_copy(update={"services": config.services | {"mobile-app": service}})
    tracker = FakeTracker()
    deps = Deps(
        config=config,
        llms={},
        tracker=tracker,  # type: ignore[arg-type]
        fixer=fixer(upstream=fake_model, egress=EGRESS),
    )
    app = build_graph(deps, InMemorySaver())
    thread: Any = {"configurable": {"thread_id": "BUG-7"}}
    ticket = {"key": "BUG-7", "summary": "TICKET-WORDS crash", "status": "ready-for-agent"}
    await app.ainvoke({"ticket": ticket}, thread)
    state = await app.ainvoke(Command(resume={"approve": True, "by": "sam"}), thread)

    first, second = state["attempts"]
    assert not first["tests_passed"] and first["stopped"] == "done", first
    assert second["tests_passed"] and second["lint_passed"] and not second["violations"], second
    assert app.get_state(thread).next == ("gate_merge",)
    assert 'return TABLE.get(key, "")' in state["patch"]
    assert "tests/test_lookup.py" in state["patch"]
    assert float(state["spent"]["fix"]) > 0
    seen = docker("logs", MODEL_NAME).decode()
    assert "TICKET-WORDS" not in seen and "did not pass" in seen
    assert git(repo, "status", "--porcelain") == ""  # the real repo was not touched

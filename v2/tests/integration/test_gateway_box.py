"""Step 7.5 for real: a box, the gateway and a pretend model in containers. No real API."""

import json
import subprocess
from collections.abc import Iterator
from decimal import Decimal
from pathlib import Path

import pytest

from adlc.core.config import load_config
from adlc.sandbox.docker import LABEL, DockerSandbox, docker, docker_sandbox
from adlc.sandbox.gateway import SANDBOX_NETWORK, Gateway, model_gateway
from tests.gitrepo import commit, git
from tests.integration.test_sandbox_image import built

KEY = "fake-real-key-123"
EGRESS = "adlc-test-egress"

FAKE_MODEL = """
import json, http.server
class Model(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        self.rfile.read(int(self.headers["content-length"]))
        print("KEY", self.headers.get("x-api-key"), flush=True)
        body = json.dumps({"type": "message", "text": "hello from the model",
                           "usage": {"input_tokens": 10, "output_tokens": 5}}).encode()
        self.send_response(200)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
http.server.HTTPServer(("0.0.0.0", 9000), Model).serve_forever()
"""


def gateway_built() -> bool:
    argv = ["docker", "image", "inspect", "adlc-gateway"]
    return built() and subprocess.run(argv, capture_output=True, timeout=30).returncode == 0


pytestmark = pytest.mark.skipif(not gateway_built(), reason="the images are not built")


@pytest.fixture(scope="module", autouse=True)
def current_gateway_image() -> None:
    """Rebuild from the source, so we never test yesterday's code. No downloads, a few seconds."""
    root = Path(__file__).parents[2]
    argv = ["docker", "build", "-q", "-f", str(root / "docker" / "gateway.Dockerfile")]
    argv += ["-t", "adlc-gateway", str(root / "src" / "adlc" / "gateway")]
    subprocess.run(argv, check=True, capture_output=True, timeout=300)


@pytest.fixture
def world(tmp_path: Path) -> Iterator[tuple[DockerSandbox, Gateway]]:
    config = load_config()
    assert config.sandbox_image
    fix = config.models["fix"]
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    sha = commit(repo, "start", "2026-12-09T10:00:00+00:00", {"a.txt": "a\n"})

    ask = (
        "import os, sys, urllib.request, json\n"
        "body = json.dumps({'model': os.environ['M'], 'max_tokens': 50}).encode()\n"
        "request = urllib.request.Request(os.environ['URL'], data=body,\n"
        "    headers={'x-api-key': 'placeholder', 'content-type': 'application/json'})\n"
        "print(urllib.request.urlopen(request, timeout=10).read().decode())\n"
    )
    docker("network", "create", "--label", LABEL, EGRESS)
    try:
        docker("run", "--detach", "--name", "adlc-fake-model", "--label", LABEL, "--network",
               EGRESS, config.sandbox_image, "python", "-u", "-c", FAKE_MODEL)  # fmt: skip
        with model_gateway(
            api_key=KEY,
            model=fix.model,
            prices=fix.prices,
            cap_usd=Decimal("1"),
            upstream="http://adlc-fake-model:9000",
            egress=EGRESS,
        ) as gateway:
            commands = {
                "ask": ["env", f"M={fix.model}", f"URL={gateway.url}/v1/messages",
                        "python", "-c", ask],
                "other": ["env", f"M={fix.model}", f"URL={gateway.url}/v1/files",
                          "python", "-c", ask],
                "direct": ["env", f"M={fix.model}", "URL=http://adlc-fake-model:9000/v1/messages",
                           "python", "-c", ask],
                "internet": ["python", "-c",
                             "import socket; socket.create_connection(('1.1.1.1', 443), 3)"],
                "env": ["env"],
            }  # fmt: skip
            with docker_sandbox(
                repo, sha, commands, config.sandbox_image, network=SANDBOX_NETWORK
            ) as box:
                yield box, gateway
    finally:
        docker("rm", "-f", "adlc-fake-model")
        docker("network", "rm", EGRESS)


def test_a_model_call_works_and_the_key_is_not_in_the_box(
    world: tuple[DockerSandbox, Gateway],
) -> None:
    box, gateway = world
    answer = box.run("ask")
    assert answer.ok, answer.output
    assert json.loads(answer.output)["text"] == "hello from the model"
    assert KEY not in box.run("env").output
    assert f"KEY {KEY}" in docker("logs", "adlc-fake-model").decode()
    assert KEY not in gateway.logs() and '"call"' in gateway.logs()


def test_nothing_else_can_be_reached(world: tuple[DockerSandbox, Gateway]) -> None:
    box, _ = world
    assert "403" in box.run("other").output
    assert not box.run("direct").ok
    assert not box.run("internet").ok
    assert docker("network", "inspect", "-f", "{{.Internal}}", SANDBOX_NETWORK).strip() == b"true"

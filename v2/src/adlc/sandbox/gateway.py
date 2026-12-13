"""Start the model gateway next to a box, and remove it afterwards. (step 7.5)

The box is on `adlc-sandbox`, an INTERNAL Docker network: no route to the internet or to this
machine. The gateway is on that network and also on a normal one, so only it can reach out.
"""

import json
import os
import subprocess
import time
import uuid
from collections.abc import Iterator, Mapping
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from decimal import Decimal

from adlc.core.config import Prices
from adlc.sandbox.docker import LABEL, SandboxError, docker

SANDBOX_NETWORK = "adlc-sandbox"
IMAGE = "adlc-gateway"
PORT = 8080


@dataclass(frozen=True)
class Gateway:
    name: str

    @property
    def url(self) -> str:
        return f"http://{self.name}:{PORT}"  # Docker resolves container names on the network

    def logs(self) -> str:
        done = subprocess.run(["docker", "logs", self.name], capture_output=True, timeout=30)
        return (done.stdout + done.stderr).decode("utf-8", errors="replace")


def ensure_network() -> None:
    try:
        internal = docker("network", "inspect", "-f", "{{.Internal}}", SANDBOX_NETWORK)
    except SandboxError:
        docker("network", "create", "--internal", "--label", LABEL, SANDBOX_NETWORK)
        return
    if internal.strip() != b"true":
        raise SandboxError(f"the network {SANDBOX_NETWORK} exists but is not internal")


@contextmanager
def model_gateway(
    *,
    api_key: str,
    model: str,
    prices: Prices,
    cap_usd: Decimal,
    upstream: str = "",
    egress: str = "bridge",
    image: str = IMAGE,
) -> Iterator[Gateway]:
    ensure_network()
    name = f"adlc-gateway-{uuid.uuid4().hex[:12]}"
    settings: Mapping[str, str] = {
        "ANTHROPIC_API_KEY": api_key,
        "GATEWAY_MODEL": model,
        "GATEWAY_CAP_USD": str(cap_usd),
        "GATEWAY_PRICES": json.dumps({k: str(v) for k, v in prices.model_dump().items()}),
        "GATEWAY_UPSTREAM": upstream,
    }
    # `--env NAME` with no value: docker takes it from our environment, so the key is never
    # on a command line, where any process on this machine could read it.
    flags = [part for key in settings for part in ("--env", key)]
    try:
        try:
            subprocess.run(
                [
                    "docker", "run", "--detach", "--pull", "never", "--name", name,
                    "--label", LABEL, "--network", SANDBOX_NETWORK, "--user", "1000:1000",
                    "--read-only", "--cap-drop", "ALL",
                    "--security-opt", "no-new-privileges", "--memory", "256m",
                    "--pids-limit", "64", *flags, image,
                ],
                env=os.environ | settings,
                capture_output=True,
                check=True,
                timeout=60,
            )  # fmt: skip
        except subprocess.CalledProcessError as failed:
            message = failed.stderr.decode("utf-8", errors="replace").strip()
            raise SandboxError(f"the gateway did not start: {message[-500:]}") from failed
        docker("network", "connect", egress, name)
        wait_until_listening(name)
        yield Gateway(name)
    finally:
        with suppress(SandboxError):
            docker("rm", "-f", name)


def wait_until_listening(name: str, seconds: float = 20) -> None:
    probe = f"import socket; socket.create_connection(('127.0.0.1', {PORT}), 1)"
    deadline = time.monotonic() + seconds
    while True:
        try:
            docker("exec", name, "python", "-c", probe)
            return
        except SandboxError:
            if time.monotonic() > deadline:
                raise
            time.sleep(0.2)

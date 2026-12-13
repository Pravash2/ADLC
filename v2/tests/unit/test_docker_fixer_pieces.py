"""The small readers inside the Docker fixer. They read text that came from outside."""

import json
import tarfile
from decimal import Decimal
from io import BytesIO

from adlc.core.config import load_config
from adlc.fix.docker_fixer import (
    DockerFixer,
    parse_report,
    read_spend,
    runner_tar,
)
from adlc.fix.toolchains import PYTHON


def test_the_last_report_line_wins_and_garbage_is_survived() -> None:
    out = 'ADLC_RESULT {"stopped": "x"}\nnoise\nADLC_RESULT {"stopped": "done"}\n'
    assert parse_report(out) == {"stopped": "done"}
    assert "note" in parse_report("ADLC_RESULT not json")
    assert "note" in parse_report("ADLC_RESULT [1]")


def test_money_comes_from_the_gateway_log() -> None:
    lines = [
        {"event": "call", "usd": "0.10", "input_tokens": "5", "output_tokens": "2"},
        {"event": "call", "usd": "0.05", "cache_read_input_tokens": "7"},
        {"event": "refused", "status": "403"},
    ]
    log = "starting\n" + "\n".join(json.dumps(line) for line in lines)
    usd, usage, refused = read_spend(log)
    assert (usd, usage.input, usage.output, usage.cache_read) == (Decimal("0.15"), 5, 2, 7)
    assert not refused
    assert read_spend(json.dumps({"event": "refused", "status": "402"}))[2]


def test_python_failed_ids_and_what_counts_as_skipped() -> None:
    out = "FAILED tests/test_a.py::test_x - KeyError: 'q'\nERROR tests/test_b.py\n1 failed"
    assert PYTHON.failed_ids(out) == {"tests/test_a.py::test_x", "tests/test_b.py"}
    assert PYTHON.nothing_ran(5, "2 deselected", True)
    assert not PYTHON.nothing_ran(5, "2 deselected", False)
    assert not PYTHON.nothing_ran(1, "deselected", True)


def test_only_the_runner_goes_into_the_box() -> None:
    with tarfile.open(fileobj=BytesIO(runner_tar())) as tar:
        names = sorted(tar.getnames())
    assert names == [
        f"adlc-runner/adlc/{n}"
        for n in (
            "__init__.py",
            "fix/__init__.py",
            "fix/box.py",
            "fix/exec.py",
            "fix/runner.py",
            "fix/toolchains.py",
            "fix/tools.py",
        )
    ]


def test_the_key_is_not_printed() -> None:
    fixer = DockerFixer("img", load_config().models["fix"], "sk-secret", ["t"], ["l"])
    assert "sk-secret" not in repr(fixer)

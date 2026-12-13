"""The per-language answers, and how a service picks one."""

from dataclasses import replace
from pathlib import Path

import pytest
from pydantic import ValidationError

from adlc.core.config import Service, load_config
from adlc.core.models import RootCause
from adlc.fix.brief import build_brief
from adlc.fix.docker_fixer import DockerFixer
from adlc.fix.toolchains import NODE, PYTHON
from adlc.fix.types import setup_for

IMAGE = "sha256:" + "a" * 64

# What `jest --ci` really prints: one file that does not load, one with a failing test.
JEST = """FAIL __tests__/App.test.tsx
  ● Test suite failed to run

    SyntaxError: Unexpected token 'export'

FAIL __tests__/stream.test.ts (5.2 s)
  ● Console

  ● parser › keeps the last chunk

    expect(received).toBe(expected)

PASS __tests__/answerWait.test.ts

Test Suites: 2 failed, 1 passed, 3 total
"""
OLD = {"__tests__/App.test.tsx", "__tests__/App.test.tsx › Test suite failed to run"}
NEW = {"__tests__/stream.test.ts", "__tests__/stream.test.ts › parser › keeps the last chunk"}


def test_node_knows_its_test_files() -> None:
    for name in ("__tests__/a.test.ts", "src/b.spec.jsx", "__tests__/helper.js"):
        assert NODE.is_test_file(name), name
    for name in ("src/a.ts", "__tests__/data.json", "node_modules/x/a.test.js", "tests/test_a.py"):
        assert not NODE.is_test_file(name), name
    assert not PYTHON.is_test_file("__tests__/a.test.ts")


def test_node_picks_tests_by_name(tmp_path: Path) -> None:
    for name in ("__tests__/stream.test.ts", "__tests__/other.test.ts", "src/stream.ts"):
        (tmp_path / name).parent.mkdir(exist_ok=True)
        (tmp_path / name).write_text("")
    tests = NODE.find_test_files(tmp_path)
    assert tests == ["__tests__/other.test.ts", "__tests__/stream.test.ts"]
    assert NODE.related_tests(["src/stream.ts"], tests) == ["__tests__/stream.test.ts"]
    assert NODE.related_tests(["README.md", "src/nothing.ts"], tests) == []
    assert NODE.expected_test("src/ui/Chat.tsx") == "__tests__/Chat.test.tsx"


def test_node_reads_jest_output() -> None:
    assert NODE.failed_ids(JEST) == OLD | NEW


def test_node_excuses_only_failures_that_were_there_before() -> None:
    assert NODE.excused(1, JEST, OLD | NEW, [])
    assert not NODE.excused(1, JEST, OLD, [])  # stream.test.ts is newly red
    assert not NODE.excused(1, "Jest crashed", OLD, [])  # nothing recognised
    assert not NODE.excused(124, JEST, OLD | NEW, [])  # a timeout is never excused
    # the agent edited the file that did not load: it must load now
    assert not NODE.excused(1, JEST, OLD | NEW, ["__tests__/App.test.tsx"])


def test_node_lint_blocks_only_new_errors() -> None:
    before = "/work/src/a.ts\n  83:59  error    'user' is never used   no-unused-vars\n"
    moved = "/work/src/a.ts\n  90:1  error  'user' is never used  no-unused-vars\n"
    more = moved + "  91:1  error  'x' is never used  no-unused-vars\n"
    assert NODE.lint_excused(1, before, moved)
    assert not NODE.lint_excused(1, before, more)
    assert not NODE.lint_excused(1, before, moved + moved)  # the same error, twice now
    assert not NODE.lint_excused(2, before, moved)  # ESLint itself broke
    assert not NODE.lint_excused(1, before, "Oops! Something went wrong")
    assert not PYTHON.lint_excused(1, "x", "x")


def test_node_never_runs_network_tests() -> None:
    assert NODE.test_args(["a.test.ts", "b.test.ts"], ["b.test.ts"], ["a.test.ts"]) == [
        "--runTestsByPath",
        "a.test.ts",
    ]
    assert NODE.test_args(["a.test.ts"], ["a.test.ts"], []) is None


def mobile(**changes: object) -> Service:
    base = load_config().services["mobile-app"].model_dump()
    return Service.model_validate(base | changes)


def test_a_service_picks_its_toolchain() -> None:
    assert setup_for(mobile(toolchain=None, sandbox_image=None)) is None
    setup = setup_for(mobile(toolchain="node", sandbox_image=IMAGE, test_command=["jest"]))
    assert setup is not None
    fixer = DockerFixer("python-image", load_config().models["fix"], "", ["pytest"], ["ruff"])
    picked = fixer.using(setup)
    assert (picked.toolchain, picked.image, picked.test_command) == ("node", IMAGE, ("jest",))
    assert fixer.using(None) == fixer == replace(fixer)


def test_a_toolchain_without_an_image_is_refused() -> None:
    with pytest.raises(ValidationError, match="sandbox_image"):
        mobile(toolchain="node", sandbox_image=None)
    with pytest.raises(ValidationError):
        mobile(toolchain="java", sandbox_image=IMAGE)  # not written yet


def test_the_agent_is_told_where_a_node_test_goes() -> None:
    rca = RootCause.model_construct(
        summary="s", fix_plan="p", files_to_change=["src/api/stream.ts"], evidence=[]
    )
    prompt = build_brief(rca, toolchain="node").prompt
    assert "(test file: __tests__/stream.test.ts)" in prompt

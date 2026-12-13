"""The tools the host-side agent loop runs inside the box."""

import sys
from pathlib import Path

import pytest

from adlc.fix.exec import run_tool
from adlc.fix.tools import Catalog

CATALOG = Catalog((sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"), ("true",))


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    (root / "app").mkdir(parents=True)
    (root / "app" / "a.py").write_text("x = 1\ny = 1\n")
    (tmp_path / "outside.txt").write_text("secret")
    return root


def test_read_search_list_write_edit(repo: Path) -> None:
    assert run_tool("read_file", {"path": "app/a.py"}, CATALOG, repo).text == "x = 1\ny = 1\n"
    assert run_tool("search", {"text": "y ="}, CATALOG, repo).text == "app/a.py:2: y = 1"
    assert run_tool("list_files", {}, CATALOG, repo).text == "app/a.py"
    edit = {"path": "app/a.py", "old": "x = 1", "new": "x = 2"}
    assert run_tool("edit_file", edit, CATALOG, repo).ok
    assert (repo / "app" / "a.py").read_text() == "x = 2\ny = 1\n"
    assert run_tool("write_file", {"path": "tests/t.py", "content": "z"}, CATALOG, repo).ok


@pytest.mark.parametrize("path", ["../outside.txt", "/etc/passwd", ".git/config", "link"])
def test_nothing_outside_the_repo(repo: Path, path: str) -> None:
    (repo / "link").symlink_to(repo.parent / "outside.txt")
    for tool, args in [
        ("read_file", {"path": path}),
        ("write_file", {"path": path, "content": "bad"}),
    ]:
        assert not run_tool(tool, args, CATALOG, repo).ok
    assert (repo.parent / "outside.txt").read_text() == "secret"


def test_an_unclear_edit_is_refused(repo: Path) -> None:
    done = run_tool("edit_file", {"path": "app/a.py", "old": " = 1", "new": ""}, CATALOG, repo)
    assert not done.ok and "2 times" in done.text


@pytest.mark.parametrize("name", ["bash", "read_file", "run_tests"])
def test_unknown_tools_and_missing_arguments(repo: Path, name: str) -> None:
    assert not run_tool(name, {}, CATALOG, repo).ok

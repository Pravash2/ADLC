"""The checks for a Node repo, in real Docker: jest and eslint with no network.

Uses any built Node sandbox (scripts/build_node_sandbox.sh); skipped if there is none.
"""

from pathlib import Path

import pytest

from adlc.core.config import load_config
from adlc.fix.docker_fixer import DockerFixer
from adlc.fix.types import Setup
from adlc.sandbox.docker import SandboxError, docker
from tests.gitrepo import commit, git

IMAGE_NAME = "adlc-sandbox-mobile"


def image_id() -> str:
    try:
        return docker("image", "inspect", "--format", "{{.Id}}", IMAGE_NAME).decode().strip()
    except SandboxError:
        return ""


pytestmark = pytest.mark.skipif(not image_id(), reason="no Node sandbox image is built")

SOURCE, TEST = "src/lookup.js", "__tests__/lookup.test.js"
BUGGY = "const unused = 1;\nmodule.exports = key => ({a: 'A'})[key].toLowerCase();\n"
FIXED = "const unused = 1;\nmodule.exports = key => (({a: 'A'})[key] || '').toLowerCase();\n"
OLD_TEST = (
    "const lookup = require('../src/lookup');\n"
    "it('finds a', () => expect(lookup('a')).toBe('a'));\n"
)
NEW_TEST = OLD_TEST + "it('survives a miss', () => expect(lookup('q')).toBe(''));\n"
FILES = {
    SOURCE: BUGGY,  # `unused` is a lint error that is there before any fix
    TEST: OLD_TEST,
    "jest.config.js": "module.exports = {};\n",
    ".eslintrc.json": '{"root": true, "env": {"node": true, "es2022": true, "jest": true},'
    ' "rules": {"no-unused-vars": "error"}}\n',
}


def make_repo(tmp_path: Path) -> tuple[Path, str]:
    repo = tmp_path / "app"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    commit(repo, "start", "2026-12-01T10:00:00+00:00", FILES)
    return repo, git(repo, "rev-parse", "HEAD").strip()


def patch_for(repo: Path, changes: dict[str, str]) -> str:
    for name, content in changes.items():
        (repo / name).write_text(content)
    patch = git(repo, "diff", "--no-renames")
    git(repo, "checkout", "-q", "--", ".")
    return patch


def test_a_node_patch_is_judged_with_jest_and_eslint(tmp_path: Path) -> None:
    repo, sha = make_repo(tmp_path)
    setup = Setup(
        "node",
        image_id(),
        ("/node_modules/.bin/jest", "--ci", "--runInBand", "--no-watchman"),
        ("/node_modules/.bin/eslint", "--quiet", "."),
    )
    fixer = DockerFixer("unused", load_config().models["fix"], "", [], [])

    def check(changes: dict[str, str]):  # type: ignore[no-untyped-def]
        patch = patch_for(repo, changes)
        return fixer.check(repo, sha, patch if patch.endswith("\n") else patch + "\n",
                           [SOURCE], setup)  # fmt: skip

    good = check({SOURCE: FIXED, TEST: NEW_TEST})
    assert good.violations == [], good.test_output
    assert good.tests_passed, good.test_output
    assert good.lint_passed, good.lint_output  # the old error is excused

    assert not check({TEST: NEW_TEST}).tests_passed  # no fix
    assert check({SOURCE: FIXED}).violations  # no reproducing test
    worse = check({SOURCE: FIXED + "const another = 2;\n", TEST: NEW_TEST})
    assert not worse.lint_passed

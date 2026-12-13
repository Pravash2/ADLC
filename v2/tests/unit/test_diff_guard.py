"""Step 7.8: every rule of the diff guard and the secret scan has a patch that breaks it."""

import pytest

from adlc.core.config import load_config
from adlc.guards.diff import is_test_file, parse_diff
from adlc.guards.diff_guard import diff_violations, is_allowed, is_blocked
from adlc.guards.secrets import secret_violations

RULES = load_config().diff
FILES = ["app/lookup.py"]


def change(path: str, *added: str, removed: tuple[str, ...] = (), mode: str = "") -> str:
    head = f"diff --git a/{path} b/{path}\n"
    head += mode or "index 111..222 100644\n"
    body = "".join(f"-{line}\n" for line in removed) + "".join(f"+{line}\n" for line in added)
    return f"{head}--- a/{path}\n+++ b/{path}\n@@ -1 +1 @@\n{body}"


def violations(patch: str, files: list[str] = FILES, blocked: tuple[str, ...] = ()) -> str:
    return "\n".join(diff_violations(parse_diff(patch), files, RULES, blocked))


def test_a_small_fix_with_its_test_passes() -> None:
    patch = change("app/lookup.py", "x = 1") + change("tests/test_lookup.py", "def test_x(): ...")
    assert violations(patch) == ""
    assert secret_violations(parse_diff(patch)) == []


def test_the_parser_keeps_each_part_exactly() -> None:
    patch = change("a.py", "one", "++ not a header", removed=("two",)) + change("b c.py", "x\f")
    first, second = parse_diff(patch)
    assert (first.path, first.added, first.removed) == (
        "a.py",
        ("one", "++ not a header"),
        ("two",),
    )
    assert second.path == "b c.py" and second.added == ("x\f",)
    assert first.text + second.text == patch
    assert parse_diff("") == []


def test_an_empty_diff_is_a_failure() -> None:
    assert "empty" in violations("")


@pytest.mark.parametrize(
    ("patch", "message"),
    [
        (change("app/other.py", "x"), "not one of the files"),
        (change("tests/test_other.py", "x"), "not one of the files"),
        (change("app/lookup.py", *["x"] * 301), "limit is 300"),
        (change("app/lookup.py", mode="new file mode 120000\n"), "symbolic link"),
        ("diff --git a/app/lookup.py b/app/lookup.py\nBinary files a and b differ\n", "binary"),
        ('diff --git "a/\\303\\251.py" "b/\\303\\251.py"\n', "unusual file name"),
        (change("app/lookup.py", "bad � byte"), "UTF-8"),
        (change("tests/test_lookup.py", mode="deleted file mode 100644\n"), "was deleted"),
        (change("tests/test_lookup.py", "pass", removed=("def test_old():",)), "tests removed"),
        (change("tests/test_lookup.py", "@pytest.mark.skip"), "skip or focus"),
        (change("tests/test_lookup.py", "@pytest.mark.xfail(strict=False)"), "skip or focus"),
        (change("tests/test_lookup.py", "it.only('x', () => {})"), "skip or focus"),
    ],
)
def test_each_rule(patch: str, message: str) -> None:
    assert message in violations(patch)


def test_too_many_files() -> None:
    names = [f"app/f{i}.py" for i in range(11)]
    assert "limit is 10" in violations("".join(change(n, "x") for n in names), names)


@pytest.mark.parametrize(
    "path",
    [
        ".github/workflows/ci.yml", "db/migrations/001.py", "package.json", "poetry.lock",
        "ios/App/Info.plist", "apps/mobile/android/build.gradle", "Podfile", "metro.config.js",
        "fastlane/Fastfile", ".env.production", "conftest.py", "tests/conftest.py", "CLAUDE.md",
        ".claude/settings.json", "requirements-dev.txt", "app/prompts/system.md", "deploy/x.sh",
    ],
)  # fmt: skip
def test_blocked_paths_even_if_the_rca_listed_them(path: str) -> None:
    assert f"blocked path: {path}" in violations(change(path, "x"), [path])


def test_a_service_can_block_more() -> None:
    assert "blocked path" in violations(change("app/lookup.py", "x"), blocked=("app/*",))
    assert not is_blocked("app/lookup.py", RULES.blocked)


def test_which_tests_belong_to_a_file() -> None:
    assert is_allowed("tests/unit/test_lookup.py", FILES)
    assert is_allowed("src/__tests__/answer.test.ts", ["src/answer.ts"])
    assert not is_allowed("test_lookup.py", FILES)  # not under tests/
    assert is_test_file("src/a.spec.tsx") and not is_test_file("app/test_data.py")


@pytest.mark.parametrize(
    "line",
    [
        'KEY = "AKIAIOSFODNN7EXAMPLE"',
        "-----BEGIN RSA PRIVATE KEY-----",
        "client = Client('sk-ant-api03-abcdefghijklmnopqrstuv')",
        "token: ghp_abcdefghijklmnopqrstuvwxyz0123456789",
        'password = "correct-horse-battery"',
        "url = 'postgresql://admin:s3cretpass@db:5432/x'",
        "SLACK = 'xoxb-1234567890-abcdefghij'",
    ],
)
def test_a_planted_secret_is_found_and_not_repeated(line: str) -> None:
    found = secret_violations(parse_diff(change("app/lookup.py", line)))
    assert found and "app/lookup.py" in found[0]
    assert line not in " ".join(found)


def test_ordinary_code_is_not_a_secret() -> None:
    patch = change("app/lookup.py", 'token = request.headers["token"]', "password = None")
    assert secret_violations(parse_diff(patch)) == []

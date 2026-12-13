"""The GitHub adapter: real git against a bare repo on disk, recorded answers for the API."""

import json
import subprocess
from pathlib import Path
from typing import Any

import httpx
import pytest

from adlc.adapters.prs.github import GitHubPRs, check_branch, git_env, make_client
from adlc.adapters.prs.local import LocalPRs
from adlc.core.config import load_config
from adlc.core.models import PullRequest
from adlc.ports import PRDraft, PRError

PATCH = """diff --git a/app.py b/app.py
--- a/app.py
+++ b/app.py
@@ -1 +1 @@
-value = 1
+value = 2
"""


def run(cwd: Path, *args: str) -> str:
    done = subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True)
    return done.stdout.strip()


class GitHub:
    """A bare repo as the remote, plus a pretend REST API."""

    def __init__(self, tmp_path: Path) -> None:
        self.local = tmp_path / "local"
        self.local.mkdir()
        run(self.local, "init", "-q", "-b", "main")
        (self.local / "app.py").write_text("value = 1\n")
        run(self.local, "add", ".")
        run(self.local, "-c", "user.name=a", "-c", "user.email=a@b", "commit", "-qm", "one")
        self.base = run(self.local, "rev-parse", "HEAD")
        self.remote = tmp_path / "remote.git"
        run(tmp_path, "clone", "-q", "--bare", str(self.local), str(self.remote))
        self.requests: list[tuple[str, str, Any]] = []
        self.pulls: list[dict[str, Any]] = []
        self.refuse: int | None = None
        self.draft_given = True
        config = load_config()
        config.services["mobile-app"].repo = "org/app"
        config.services["mobile-app"].repo_path = self.local
        config.services["mobile-app"].target_branch = "main"
        config.services["mobile-app"].accept_reports = False
        self.config = config
        self.kept = tmp_path / "prs"

    def handle(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content) if request.content else None
        self.requests.append((request.method, request.url.path, body))
        if self.refuse:
            return httpx.Response(self.refuse, json={"message": "no"})
        if request.method == "GET":
            head = request.url.params.get("head")
            return httpx.Response(200, json=[p for p in self.pulls if p["head_name"] == head])
        assert body is not None
        pull = {
            "number": 7,
            "html_url": "https://github.com/org/app/pull/7",
            "state": "open",
            "draft": self.draft_given and body["draft"],
            "head_name": f"org:{body['head']}",
        }
        self.pulls.append(pull)
        return httpx.Response(201, json=pull)

    def prs(self, remote: str | None = None) -> GitHubPRs:
        client = make_client("TOKEN", transport=httpx.MockTransport(self.handle))
        return GitHubPRs(
            client,
            self.config,
            "TOKEN",
            LocalPRs(self.kept),
            remote_url=lambda repo: remote or str(self.remote),
        )

    def draft(self, branch: str = "adlc/SCRUM-1-crash", patch: str = PATCH) -> PRDraft:
        return PRDraft(
            key="SCRUM-1",
            branch=branch,
            title="SCRUM-1: fix the crash",
            body="why",
            patch=patch,
            service="mobile-app",
            base_sha=self.base,
        )

    def branches(self) -> dict[str, str]:
        out = run(self.remote, "for-each-ref", "--format=%(refname:short) %(objectname)", "refs")
        return dict(line.split() for line in out.splitlines())


async def test_push_and_draft_pr(tmp_path: Path) -> None:
    hub = GitHub(tmp_path)
    pr = await hub.prs().open(hub.draft())
    assert (pr.number, pr.repo, pr.draft) == (7, "org/app", True)
    assert hub.branches()["adlc/SCRUM-1-crash"] == pr.sha
    assert hub.branches()["main"] == hub.base  # main never moves
    assert run(hub.remote, "show", f"{pr.sha}:app.py") == "value = 2"
    assert run(hub.remote, "log", "-1", "--format=%an", pr.sha) == "adlc-bot"
    posted = [body for method, _, body in hub.requests if method == "POST"]
    assert posted[0]["draft"] is True and posted[0]["base"] == "main"
    assert run(hub.local, "branch", "--list", "adlc/*") == ""  # your clone is not touched


async def test_a_resumed_run_pushes_and_opens_nothing_twice(tmp_path: Path) -> None:
    hub = GitHub(tmp_path)
    first = await hub.prs().open(hub.draft())
    again = await hub.prs().open(hub.draft())
    assert again == first
    assert [m for m, _, _ in hub.requests].count("POST") == 1
    assert len(hub.branches()) == 2


async def test_someone_elses_commit_is_never_overwritten(tmp_path: Path) -> None:
    hub = GitHub(tmp_path)
    run(hub.remote, "update-ref", "refs/heads/adlc/SCRUM-1-crash", hub.base)
    pr = await hub.prs().open(hub.draft())
    assert pr.branch == "adlc/SCRUM-1-crash-2"
    assert hub.branches()["adlc/SCRUM-1-crash"] == hub.base


@pytest.mark.parametrize("branch", ["main", "feature/x", "adlc"])
async def test_only_adlc_branches(tmp_path: Path, branch: str) -> None:
    hub = GitHub(tmp_path)
    with pytest.raises(PRError, match="refusing"):
        await hub.prs().open(hub.draft(branch=branch))
    assert hub.branches() == {"main": hub.base}
    assert hub.requests == []


def test_the_target_branch_is_refused_even_with_the_prefix() -> None:
    with pytest.raises(PRError):
        check_branch("adlc/live", "adlc/live")


async def test_a_pr_that_is_not_a_draft_is_an_error(tmp_path: Path) -> None:
    hub = GitHub(tmp_path)
    hub.draft_given = False
    with pytest.raises(PRError, match="not a draft"):
        await hub.prs().open(hub.draft())


@pytest.mark.parametrize("how", ["push", "api"])
async def test_a_refusal_keeps_the_work_and_hides_the_token(tmp_path: Path, how: str) -> None:
    hub = GitHub(tmp_path)
    remote = str(tmp_path / "nowhere.git") if how == "push" else None
    hub.refuse = 403 if how == "api" else None
    with pytest.raises(PRError, match="kept in") as caught:
        await hub.prs(remote).open(hub.draft())
    assert (hub.kept / "SCRUM-1.patch").read_text() == PATCH
    assert "TOKEN" not in str(caught.value)


def test_the_token_is_only_in_the_environment() -> None:
    env = git_env("sekret")
    assert env["GIT_CONFIG_GLOBAL"] == "/dev/null"
    assert "sekret" not in " ".join(env.values())  # base64, and never on a command line
    assert env["GIT_CONFIG_KEY_0"].endswith("extraHeader")


async def reading(answer: dict[str, Any]) -> GitHubPRs:
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json=answer))
    client = make_client("T", transport=transport)
    return GitHubPRs(client, load_config(), "T", LocalPRs(Path("unused")))


PR = PullRequest(branch="adlc/x", title="t", url="u", number=7, repo="org/app", sha="abc")


@pytest.mark.parametrize(
    ("answer", "status", "by"),
    [
        ({"merged": True, "state": "closed", "merged_by": {"login": "sam"}}, "merged", "sam"),
        ({"merged": False, "state": "closed"}, "closed", ""),
        ({"merged": False, "state": "open"}, "open", ""),
    ],
)
async def test_reading_the_state(answer: dict[str, Any], status: str, by: str) -> None:
    state = await (await reading(answer | {"head": {"sha": "abc"}})).state(PR)
    assert (state.status, state.by, state.sha) == (status, by, "abc")


def check(name: str, conclusion: str | None) -> dict[str, Any]:
    status = "completed" if conclusion else "in_progress"
    return {"name": name, "status": status, "conclusion": conclusion}


@pytest.mark.parametrize(
    ("runs", "status", "failed"),
    [
        ([], "pending", ()),
        ([check("a", "success"), check("b", None)], "pending", ()),
        ([check("a", "success"), check("b", "skipped")], "passed", ()),
        ([check("b", "failure"), check("a", "timed_out")], "failed", ("a", "b")),
    ],
)
async def test_reading_the_checks(
    runs: list[dict[str, Any]], status: str, failed: tuple[str, ...]
) -> None:
    result = await (await reading({"check_runs": runs})).checks(PR, "abc")
    assert (result.status, result.failed) == (status, failed)

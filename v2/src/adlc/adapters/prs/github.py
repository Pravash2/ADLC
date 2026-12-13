"""Draft pull requests on GitHub. (steps 8.2, 8.3, 8.5)

The push happens here, on the host: the sandbox never sees the token or the network.

What this adapter can never do, by construction:
- push anything but a new `adlc/*` branch (never main, never with --force);
- open a pull request that is not a draft;
- merge or close anything.

A push is safe to repeat. The commit is dated like its base commit, so the same patch always
makes the same commit: if the branch already holds it, there is nothing to do.
"""

import asyncio
import base64
import os
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx

from adlc.adapters.prs.branch import PREFIX
from adlc.adapters.prs.local import LocalPRs
from adlc.core.config import AdlcConfig
from adlc.core.models import PullRequest
from adlc.core.retry import RetryTransport
from adlc.ports import CIResult, PRDraft, PRError, PRState
from adlc.privacy.redact import redact_text

API = "https://api.github.com"
BOT = "adlc-bot"
BOT_EMAIL = "adlc-bot@users.noreply.github.com"
PROTECTED = {"main", "master", "develop", "release", "production"}
RED = {"failure", "timed_out", "cancelled", "action_required", "startup_failure", "stale"}
MAX_BRANCHES = 5  # <name>, <name>-2 ... when someone else's commit already sits on a name


def make_client(
    token: str,
    base_url: str = API,
    timeout: float = 30.0,
    transport: httpx.AsyncBaseTransport | None = None,
) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        base_url=base_url,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        },
        timeout=timeout,
        transport=transport or RetryTransport(),
    )


def check_branch(branch: str, target: str) -> None:
    """Raise unless `branch` is one the agent may push."""
    if not branch.startswith(PREFIX) or branch == target or branch in PROTECTED:
        raise PRError(f"refusing to push to {branch!r}: only {PREFIX}* branches")


def git_env(token: str, date: str = "") -> dict[str, str]:
    """A clean environment: no personal config, hooks or saved passwords of whoever runs this.
    The token travels as an HTTP header in an environment variable, never in a command line."""
    basic = base64.b64encode(f"x-access-token:{token}".encode()).decode()
    env = {
        "PATH": os.environ.get("PATH", ""),
        "HOME": tempfile.gettempdir(),
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_CONFIG_COUNT": "1",
        "GIT_CONFIG_KEY_0": "http.https://github.com/.extraHeader",
        "GIT_CONFIG_VALUE_0": f"AUTHORIZATION: basic {basic}",
        "GIT_AUTHOR_NAME": BOT,
        "GIT_AUTHOR_EMAIL": BOT_EMAIL,
        "GIT_COMMITTER_NAME": BOT,
        "GIT_COMMITTER_EMAIL": BOT_EMAIL,
    }
    if date:
        env |= {"GIT_AUTHOR_DATE": date, "GIT_COMMITTER_DATE": date}
    return env


async def git(env: dict[str, str], cwd: Path, *args: str) -> str:
    process = await asyncio.create_subprocess_exec(
        "git",
        "-c",
        "core.hooksPath=/dev/null",
        *args,
        cwd=cwd,
        env=env,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    out, err = await process.communicate()
    if process.returncode != 0:
        why = redact_text(err.decode(errors="replace").strip())[-300:]
        raise PRError(f"git {args[0]} failed: {why}")
    return out.decode(errors="replace").strip()


class GitHubPRs:
    def __init__(
        self,
        client: httpx.AsyncClient,
        config: AdlcConfig,
        token: str,
        keep: LocalPRs,  # where the patch goes if GitHub says no, so the work is not lost
        remote_url: Callable[[str], str] = lambda repo: f"https://github.com/{repo}.git",
    ) -> None:
        self._client = client
        self._config = config
        self._token = token
        self._keep = keep
        self._remote_url = remote_url

    async def open(self, draft: PRDraft) -> PullRequest:
        service = self._config.services[draft.service]
        try:
            check_branch(draft.branch, service.target_branch)
            branch, sha = await self._push(
                service.repo_path.expanduser(), service.repo, service.target_branch, draft
            )
            data = await self._find_or_create(service.repo, branch, service.target_branch, draft)
        except PRError as error:
            kept = await self._keep.open(draft)
            raise PRError(f"{error}. The change is kept in {kept.url}") from error
        return PullRequest(
            branch=branch,
            title=draft.title,
            url=data["html_url"],
            number=data["number"],
            repo=service.repo,
            sha=sha,
        )

    async def _push(self, source: Path, repo: str, target: str, draft: PRDraft) -> tuple[str, str]:
        """Commit the patch in a throwaway clone and push it. Returns (branch, commit)."""
        url = self._remote_url(repo)
        with tempfile.TemporaryDirectory(prefix="adlc-push-") as tmp:
            work, patch = Path(tmp) / "work", Path(tmp) / "change.patch"
            patch.write_bytes(draft.patch.encode())
            env = git_env(self._token)
            await git(env, Path(tmp), "clone", "-q", "--no-checkout", str(source), str(work))
            base = draft.base_sha or await git(env, source, "rev-parse", target)
            date = await git(env, work, "log", "-1", "--format=%cI", base)
            env = git_env(self._token, date)
            await git(env, work, "checkout", "-q", "--detach", base)
            await git(env, work, "apply", "--index", "--binary", str(patch))
            await git(env, work, "commit", "-q", "--no-gpg-sign", "-m", draft.title)
            sha = await git(env, work, "rev-parse", "HEAD")
            for n in range(1, MAX_BRANCHES + 1):
                branch = draft.branch if n == 1 else f"{draft.branch}-{n}"
                found = await git(env, work, "ls-remote", url, f"refs/heads/{branch}")
                if not found:
                    await git(env, work, "push", "-q", url, f"{sha}:refs/heads/{branch}")
                    return branch, sha
                if found.split()[0] == sha:
                    return branch, sha  # we pushed it before the process stopped
            raise PRError(f"{draft.branch} and {MAX_BRANCHES - 1} more names are already taken")

    async def _call(self, method: str, path: str, **kwargs: Any) -> Any:
        try:
            response = await self._client.request(method, path, **kwargs)
        except httpx.HTTPError as error:
            raise PRError(f"GitHub could not be reached ({type(error).__name__})") from error
        if response.status_code >= 300:
            raise PRError(f"GitHub said {response.status_code} to {method} {path}")
        return response.json()

    async def _find_or_create(
        self, repo: str, branch: str, target: str, draft: PRDraft
    ) -> dict[str, Any]:
        head = f"{repo.split('/')[0]}:{branch}"
        found = await self._call(
            "GET", f"/repos/{repo}/pulls", params={"head": head, "state": "all"}
        )
        data: dict[str, Any] = found[0] if found else {}
        if not data:
            body = {
                "title": draft.title,
                "head": branch,
                "base": target,
                "body": draft.body,
                "draft": True,
            }
            data = await self._call("POST", f"/repos/{repo}/pulls", json=body)
        if data.get("state") == "open" and not data.get("draft"):
            raise PRError("the pull request is not a draft")
        return data

    async def state(self, pr: PullRequest) -> PRState:
        data = await self._call("GET", f"/repos/{pr.repo}/pulls/{pr.number}")
        if data.get("merged"):
            by = (data.get("merged_by") or {}).get("login", "")
            return PRState("merged", by=by, sha=data["head"]["sha"])
        status = "closed" if data.get("state") == "closed" else "open"
        return PRState(status, sha=data["head"]["sha"])

    async def checks(self, pr: PullRequest, sha: str) -> CIResult:
        data = await self._call(
            "GET", f"/repos/{pr.repo}/commits/{sha}/check-runs", params={"per_page": 100}
        )
        runs = data.get("check_runs", [])
        if not runs or any(r.get("status") != "completed" for r in runs):
            return CIResult("pending")
        failed = tuple(sorted(r["name"] for r in runs if r.get("conclusion") in RED))
        return CIResult("failed" if failed else "passed", failed)

    async def comment(self, pr: PullRequest, body: str) -> None:
        await self._call(
            "POST", f"/repos/{pr.repo}/issues/{pr.number}/comments", json={"body": body}
        )

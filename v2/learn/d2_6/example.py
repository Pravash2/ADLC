"""Why a re-run step can post twice, and how a "done list" stops it."""

import contextlib

sent: list[str] = []
done: set[str] = set()  # the done list; in real life, a row in Postgres


def post_plain() -> None:
    sent.append("RCA ready")  # the side effect: a comment on the ticket


def post_once(key: str) -> None:
    if key in done:  # 1. already done? skip
        return
    sent.append("RCA ready")  # 2. do it
    done.add(key)  # 3. only then write it down


def run_step(post, crash: bool) -> None:
    post()
    if crash:  # the process dies AFTER posting, before the step is saved
        raise RuntimeError("crash")


for name, post in [("plain", post_plain), ("once ", lambda: post_once("T-1:post_rca"))]:
    sent.clear(), done.clear()
    for crash in (True, False):  # the step is run again from its first line
        with contextlib.suppress(RuntimeError):
            run_step(post, crash)
    print(name, "->", len(sent), "comment(s)")

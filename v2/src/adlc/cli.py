"""The command line:  uv run adlc run|approve|reject|revise|merge|close|status <KEY>
                  uv run adlc pause|unpause
                  uv run adlc webhook [--host H] [--port N]   (Jira calls this; wakes serve)
                  uv run adlc serve [--tickets <file.json>]   (no file: Jira, from .env)
                  uv run adlc memory list|seed|forget [service id]
                  uv run adlc cleanup | monitor [--once]
                  uv run adlc eval [--yes]                    (score root causes on past bugs)
                  uv run adlc api [--port N] [--user NAME]    (for the dashboard)

Each command opens its own connection, does one thing and exits. The run waits in Postgres
between commands, so `approve` can come hours or days after `run`.
Exit codes: 0 fine, 1 the command made no sense (no such run, wrong gate), 2 bad arguments.
"""

import argparse
import asyncio
import getpass
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import uvicorn
import yaml
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from adlc.api.app import create_app
from adlc.api.overview import SKILLS_DIR
from adlc.auth import add_user, find_user, password_problem, set_password
from adlc.core.config import AdlcConfig
from adlc.core.enums import Role
from adlc.core.models import GateAnswer, Ticket
from adlc.core.settings import Settings, load_settings
from adlc.db.repos import get_or_create_org
from adlc.db.tables import User
from adlc.graph.gates import approvers_for, why_not
from adlc.graph.lifecycle import resume_tracked, start_tracked
from adlc.graph.runner import RunView, thread_config, view
from adlc.llm.factory import ModelSetupError
from adlc.ops.evals import load_cases, mark, run_evals
from adlc.ops.health import (
    CHECK_SECONDS,
    Alerter,
    check_health,
    waiting_for_people,
    webhook_sender,
)
from adlc.ops.retention import clean_up
from adlc.serve import serve
from adlc.skills.files import write_skills
from adlc.skills.scan import scan
from adlc.webhook import run_webhook
from adlc.wiring import V2, Harness, SetupError, configured, open_harness

NOTES_FILE = V2 / "config" / "memory_notes.yaml"
KIND_NAMES = {"notes": "note", "fixes": "fix "}
GATE_COMMANDS = ("approve", "reject", "revise", "merge", "close")


def decision_for(command: str, by: str, note: str) -> tuple[str, GateAnswer]:
    """Which gate a command answers, and the answer it sends."""
    answers = {
        "approve": ("rca", GateAnswer(approve=True, by=by)),
        "reject": ("rca", GateAnswer(approve=False, by=by, note=note)),
        "revise": ("rca", GateAnswer(revise=True, by=by, note=note)),
        "merge": ("merge", GateAnswer(merged=True, by=by)),
        "close": ("merge", GateAnswer(merged=False, by=by)),
    }
    return answers[command]


def describe(run: RunView) -> str:
    if run.waiting_on:
        return f"{run.key}: waiting at gate '{run.waiting_on}'"
    return f"{run.key}: finished, outcome: {run.outcome}"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="adlc")
    sub = parser.add_subparsers(dest="cmd", required=True)

    run = sub.add_parser("run", help="start a run for a ticket")
    run.add_argument("key")
    run.add_argument("--summary", required=True)
    run.add_argument("--service", default=None, help="a service name from adlc.yaml")

    for name in (*GATE_COMMANDS, "status"):
        cmd = sub.add_parser(name)
        cmd.add_argument("key")
        if name in GATE_COMMANDS:
            cmd.add_argument("--by", default="cli")
            cmd.add_argument("--note", default="")

    for name in ("pause", "unpause"):  # no ticket key: these switch intake for everyone
        sub.add_parser(name, help=f"{name} claiming of new tickets").add_argument(
            "--by", default="cli"
        )

    serve_cmd = sub.add_parser("serve", help="poll the tracker and start runs, until Ctrl-C")
    serve_cmd.add_argument("--tickets", default=None, help="file tracker JSON; omit to use Jira")
    serve_cmd.add_argument("--interval", type=float, default=None, help="seconds between polls")

    memory = sub.add_parser("memory", help="what the agent remembers: list, seed, forget")
    memory.add_argument("action", choices=["list", "seed", "forget"])
    memory.add_argument("service", nargs="?")
    memory.add_argument("id", nargs="?")

    api = sub.add_parser("api", help="the dashboard's API, on this machine only")
    api.add_argument("--port", type=int, default=8765)
    api.add_argument("--user", default="dashboard", help="the name recorded on approvals")

    evals = sub.add_parser("eval", help="score the root-cause step on past bugs")
    evals.add_argument("--cases", default=str(V2 / "evals" / "cases"))
    evals.add_argument("--out", default=str(V2.parent / "docs" / "evals"))
    evals.add_argument("--yes", action="store_true", help="agree to the cost of real models")

    sub.add_parser("cleanup", help="delete what is past its retention window")
    monitor = sub.add_parser("monitor", help="health checks every 5 minutes, with alerts")
    monitor.add_argument("--once", action="store_true")

    user = sub.add_parser("user", help="dashboard logins: add, reset or list people")
    user.add_argument("action", choices=["add", "reset", "list"])
    user.add_argument("email", nargs="?")
    user.add_argument("--name", default="")
    user.add_argument("--role", choices=[r.value for r in Role], default=Role.viewer.value)

    skills = sub.add_parser("skills", help="draft a project's skills from its repo")
    skills.add_argument("service", help="a service in adlc.yaml")
    skills.add_argument("--write", action="store_true", help="save them (people's edits are kept)")

    hook = sub.add_parser("webhook", help="receive Jira webhooks and wake `serve`")
    hook.add_argument("--host", default="127.0.0.1", help="bind address (put a proxy in front)")
    hook.add_argument("--port", type=int, default=8099)
    return parser


def ask_password(prompt: Callable[[str], str] = getpass.getpass) -> str:
    """Typed twice and never echoed, logged or passed on the command line (shell history)."""
    while True:
        first = prompt("Password (12+ characters): ")
        if problem := password_problem(first):
            print(problem)
            continue
        if prompt("Again: ") == first:
            return first
        print("They do not match. Try again.")


async def user_command(
    args: argparse.Namespace, harness: Harness, prompt: Callable[[str], str] = getpass.getpass
) -> int:
    async with harness.sessions() as session:
        if args.action == "list":
            rows = (
                (await session.execute(select(User).where(User.org_id == harness.org_id)))
                .scalars()
                .all()
            )
            for row in rows:
                if not row.email.endswith("@local.invalid"):
                    print(f"{row.email}  {row.name}  {row.role}")
            return 0
        if not args.email:
            print("Give an email: adlc user add sam@example.com --name Sam --role admin")
            return 2
        if args.action == "add":
            password = ask_password(prompt)
            try:
                await add_user(
                    session, harness.org_id, args.email, args.name or args.email.split("@")[0],
                    Role(args.role), password, must_change=False,
                )  # fmt: skip
            except ValueError as error:
                print(error)
                return 1
            await session.commit()
            print(f"Added {args.email} as {args.role}. Set ADLC_LOGIN=password to require it.")
            return 0
        found = await find_user(session, harness.org_id, args.email)
        if found is None:
            print(f"No account for {args.email}")
            return 1
        await set_password(session, found, ask_password(prompt), must_change=False)
        await session.commit()
        print(f"New password set for {args.email}. Their sessions have ended.")
        return 0


def skills_command(args: argparse.Namespace, config: AdlcConfig) -> int:
    """Print what a repo scan drafts for a service; with --write, save the skill files."""
    service = config.services.get(args.service)
    if service is None:
        print(f"No service called {args.service}. Known: {', '.join(config.services)}")
        return 2
    found = scan(service.repo_path)
    branch = found.target_branch
    note = (
        "" if branch.name == service.target_branch else f" (adlc.yaml says {service.target_branch})"
    )
    print(f"target_branch: {branch.name}{note}\n  why: {branch.reason}")
    for skill in found.skills:
        print(f"skill {skill.name}: applies to {', '.join(skill.applies_to)}; "
              f"from {', '.join(skill.detected_from)}")  # fmt: skip
    if not args.write:
        print("Nothing saved. Add --write to save them under skills/" + args.service)
        return 0
    done = write_skills(SKILLS_DIR, args.service, found.skills)
    print(f"written: {', '.join(done['written']) or 'none'}")
    print(f"kept (a person wrote or edited them): {', '.join(done['kept']) or 'none'}")
    return 0


async def run_cli(argv: list[str]) -> int:
    args = build_parser().parse_args(argv)
    settings = load_settings()
    url = settings.database_url.get_secret_value()
    if args.cmd == "skills":
        return skills_command(args, configured(settings))
    if args.cmd == "serve":
        return await serve(url, Path(args.tickets) if args.tickets else None, args.interval)
    try:
        if args.cmd == "webhook":
            return await webhook_command(url, settings, args)
        async with open_harness(url, settings) as harness:
            if args.cmd in ("pause", "unpause"):
                await harness.state.set_paused(args.cmd == "pause", by=args.by)
                print(f"intake {args.cmd}d by {args.by}")
                return 0
            if args.cmd == "api":
                app = create_app(harness, args.user)
                server = uvicorn.Config(app, host="127.0.0.1", port=args.port, log_level="info")
                await uvicorn.Server(server).serve()
                return 0
            if args.cmd == "eval":
                return await eval_command(args, harness)
            if args.cmd == "user":
                return await user_command(args, harness)
            if args.cmd == "memory":
                return await memory_command(args, harness)
            if args.cmd == "cleanup":
                done = await clean_up(harness.sessions, harness.org_id, harness.saver)
                print(done)
                return 0
            if args.cmd == "monitor":
                return await monitor_command(args, harness)
            return await _dispatch(args, harness)
    except (SetupError, ModelSetupError) as error:
        print(error)
        return 1


async def webhook_command(url: str, settings: Settings, args: argparse.Namespace) -> int:
    if settings.jira_webhook_secret is None:
        print("set JIRA_WEBHOOK_SECRET in .env (the same secret you give Jira)")
        return 1
    engine = create_async_engine(url)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with sessions() as session:
            org = await get_or_create_org(session, "local", "Local")
            await session.commit()
        secret = settings.jira_webhook_secret.get_secret_value()
        project = configured(settings).tracker.project
        await run_webhook(sessions, org.id, secret, project, args.host, args.port)
        return 0
    finally:
        await engine.dispose()


async def memory_command(args: argparse.Namespace, harness: Harness) -> int:
    memory = harness.memory
    if args.action == "seed":
        notes = yaml.safe_load(NOTES_FILE.read_text(encoding="utf-8"))
        for service, entries in notes.items():
            for name, text in entries.items():
                await memory.add_note(service, name, text)
            print(f"{service}: {len(entries)} notes loaded")
        return 0
    if args.action == "list":
        for service in harness.config.services:
            for kind, entry_id, value in await memory.entries(service):
                text = value.get("note") or value.get("cause", "")
                print(f"{service}  {KIND_NAMES[kind]}  {entry_id}  {text[:80]}")
        return 0
    if not args.service or not args.id:
        print("usage: adlc memory forget <service> <id>")
        return 1
    if not await memory.forget(args.service, args.id):
        print(f"nothing called {args.id} for {args.service}")
        return 1
    print(f"forgot {args.id}")
    return 0


async def eval_command(args: argparse.Namespace, harness: Harness) -> int:
    cases = load_cases(Path(args.cases))
    if not cases:
        print(f"no cases in {args.cases} (see evals/README.md)")
        return 1
    config = harness.config
    if config.models["rca"].provider != "mock" and not args.yes:
        worst = config.caps.rca_usd * len(cases)
        print(f"{len(cases)} cases with a real model, up to ${worst}. Add --yes to run them.")
        return 1
    if "rca" not in harness.llms():
        print("no root-cause model: set ADLC_MODELS (paid) or ADLC_SCENARIO (recorded)")
        return 1
    scores = await run_evals(cases, config, harness.llms, Path(args.out))
    for s in scores:
        print(f"{s.id}: files {mark(s.files_ok)}, cause {mark(s.cause_ok)}, ${s.usd}")
    print(f"reports written to {args.out}")
    return 0


async def monitor_command(args: argparse.Namespace, harness: Harness) -> int:
    async with httpx.AsyncClient(timeout=10) as client:
        hook = harness.settings.alert_webhook_url

        async def to_console(message: str) -> None:
            print(message)

        send = webhook_sender(hook.get_secret_value(), client) if hook else to_console
        alerter = Alerter(send)
        while True:
            found = await check_health(harness.sessions, harness.org_id, harness.config)
            waiting = await waiting_for_people(harness.sessions, harness.org_id)
            await alerter.report(found + waiting)  # each one is announced once
            if args.once:
                print("healthy" if not found else f"{len(found)} problem(s)")
                return 1 if found else 0
            await asyncio.sleep(CHECK_SECONDS)


async def _dispatch(args: argparse.Namespace, harness: Harness) -> int:
    state = harness.state
    graph: Any = harness.graph_for(args.key)
    current = await view(graph, args.key)

    if args.cmd == "run":
        if current is not None:
            print(f"{args.key} already has a run. {describe(current)}")
            return 1
        ticket = Ticket(
            key=args.key,
            summary=args.summary,
            status="ready-for-agent",
            labels=[args.service] if args.service else [],
        )
        print(describe(await start_tracked(graph, state, ticket)))
        return 0

    if current is None:
        print(f"no run for {args.key}")
        return 1

    if args.cmd == "status":
        print(describe(current))
        return 0

    gate, answer = decision_for(args.cmd, args.by, args.note)
    if current.waiting_on != gate:
        print(f"{args.key} is not waiting at gate '{gate}'. {describe(current)}")
        return 1
    if args.cmd == "revise" and not args.note.strip():
        print("say what to look at: --note <your hint>")
        return 1
    if gate == "rca":  # check who is answering BEFORE anything is sent into the run
        saved = await graph.aget_state(thread_config(args.key))
        service = saved.values.get("triage", {}).get("service", "")
        if problem := why_not(args.by, approvers_for(harness.config, service)):
            print(problem)
            return 1
    print(describe(await resume_tracked(graph, state, args.key, answer)))
    return 0


def main() -> None:
    raise SystemExit(asyncio.run(run_cli(sys.argv[1:])))


if __name__ == "__main__":
    main()

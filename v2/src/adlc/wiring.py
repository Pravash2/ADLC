"""One place that builds the real parts from config and .env. `serve`, the CLI and the API all
use it, so they cannot drift apart.

Three ways to run, picked by what is set:
    nothing           stub nodes and printed ticket writes (the early local mode)
    ADLC_SCENARIO     recorded crash, logs and model answers; real repo, git and Docker; free
    real keys         real models and sources (paid)

With a real Jira, stubs are refused: a made-up root cause must never reach a real ticket.
"""

from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from adlc.adapters.errors import sentry
from adlc.adapters.errors.fixture import FixtureErrorSource
from adlc.adapters.logs import elastic
from adlc.adapters.logs.fixture import FixtureLogSource
from adlc.adapters.prs import github
from adlc.adapters.prs.local import LocalPRs
from adlc.adapters.tracker.file import FileTracker
from adlc.adapters.tracker.jira_dc import JiraCloudTracker, JiraDCTracker, make_cookie_client
from adlc.adapters.tracker.jira_dc import make_client as jira_client
from adlc.adapters.tracker.jira_mcp import JiraMCPTracker, mcp_call
from adlc.core.config import DEFAULT_PATH, AdlcConfig, load_config
from adlc.core.models import ErrorEvent, GateAnswer, LogLine, PullRequest
from adlc.core.settings import Settings
from adlc.db.effect_log import PostgresEffectLog
from adlc.db.intake_state import IntakeState
from adlc.db.recorder import PostgresRecorder
from adlc.db.repos import get_or_create_org
from adlc.fix.docker_fixer import DockerFixer
from adlc.fix.loop_fixer import LoopFixer
from adlc.fix.types import Fixer
from adlc.graph.build import build_graph
from adlc.graph.checkpoint import open_saver
from adlc.graph.gate_poller import Waiting
from adlc.graph.lifecycle import resume_tracked
from adlc.graph.runner import gate_waiting, thread_config
from adlc.graph.state import Deps
from adlc.guards.tracker_guard import TrackerGuard
from adlc.llm.base import LLM
from adlc.llm.factory import api_key, build_llms, llm_session
from adlc.llm.mock import MockLLM
from adlc.memory import Memory, open_memory
from adlc.ops.tracing import TracingRecorder
from adlc.ops.tracing import make_client as trace_client
from adlc.ports import (
    ErrorSource,
    LogSearch,
    LogSource,
    PRWatcher,
    PullRequests,
    Recorder,
    TicketWriter,
    Tracker,
)

V2 = Path(__file__).resolve().parents[2]
SENTRY_URL = "https://sentry.io"


class SetupError(Exception):
    """Something needed is not configured."""


class ConsoleTracker:
    """No tracker configured: ticket writes are printed."""

    async def comment(self, key: str, body: str) -> None:
        print(f"[{key} comment] {body.splitlines()[0]}")

    async def add_label(self, key: str, label: str) -> None:
        print(f"[{key} label] {label}")

    async def remove_label(self, key: str, label: str) -> None:
        print(f"[{key} label removed] {label}")

    async def transition(self, key: str, status: str) -> None:
        print(f"[{key} status] {status}")


class NoLogs:
    async def logs_for(self, event: ErrorEvent) -> list[LogLine]:
        return []


def configured(settings: Settings) -> AdlcConfig:
    path = Path(settings.adlc_config) if settings.adlc_config else DEFAULT_PATH
    return load_config(path).with_models(settings.adlc_models)


@dataclass
class Harness:
    config: AdlcConfig
    settings: Settings
    engine: AsyncEngine
    sessions: async_sessionmaker[AsyncSession]
    org_id: Any
    state: IntakeState
    saver: Any
    memory: Memory
    recorder: Recorder
    tracker: Tracker | None  # None: ticket writes are only printed
    is_jira: bool = False
    errors: ErrorSource | None = None
    error_logs: LogSource | None = None
    log_search: LogSearch | None = None
    prs: PullRequests | None = None
    watcher: PRWatcher | None = None
    shared_llms: dict[str, LLM] = field(default_factory=dict)  # real adapters, reused

    # ---- the parts that are new for every run ----

    def llms(self) -> dict[str, LLM]:
        if not self.settings.adlc_scenario:
            return self.shared_llms
        folder = Path(self.settings.adlc_scenario) / "llm"
        out: dict[str, LLM] = {}
        for stage, model in self.config.models.items():
            if model.provider == "mock" and (folder / f"{stage}.json").exists():
                out[stage] = MockLLM.from_dir(folder, model.model)  # replays from the start
        return out | self.shared_llms

    def fixer(self) -> Fixer | None:
        model = self.config.models["fix"]
        scripted = Path(self.settings.adlc_scenario or "/nonexistent") / "llm" / "fix.json"
        image = self.config.sandbox_image
        if image is None or (model.provider == "mock" and not scripted.is_file()):
            return None
        commands = self.config.commands("python")
        common: dict[str, Any] = {
            "image": image,
            "model": model,
            "test_command": commands["tests"],
            "lint_command": commands["lint"],
            "network_tests": self.config.network_tests,
            "max_turns": self.config.caps.fix_steps,
            "minutes": self.config.caps.fix_minutes,
        }
        if model.provider == "anthropic":  # the Agent SDK in the box, behind the gateway
            return DockerFixer(api_key=api_key(self.settings, "anthropic"), **common)

        @asynccontextmanager
        async def session() -> AsyncIterator[LLM]:
            if model.provider == "mock":
                yield MockLLM.from_dir(scripted.parent, model.model)
            else:
                async with llm_session(model, api_key(self.settings, model.provider)) as llm:
                    yield llm

        return LoopFixer(api_key="", session=session, **common)

    def writer(self, key: str) -> TicketWriter:
        """A writer that can only touch this one ticket, and only while it has the label."""
        if self.tracker is None:
            return ConsoleTracker()
        return TrackerGuard(
            self.tracker, key, self.config.labels.intake, self.config.tracker.project
        )

    def deps_for(self, key: str, tracker: TicketWriter | None = None) -> Deps:
        return Deps(
            config=self.config,
            llms=self.llms(),
            tracker=tracker or self.writer(key),
            effects=PostgresEffectLog(self.sessions, self.org_id),
            recorder=self.recorder,
            errors=self.errors,
            error_logs=self.error_logs,
            log_search=self.log_search,
            fixer=self.fixer(),
            prs=self.prs,
            memory=self.memory,
        )

    def graph_for(self, key: str) -> Any:
        return build_graph(self.deps_for(key), self.saver)

    def reading_graph(self, key: str) -> Any:
        """Only for looking at a saved run. It cannot write to Jira, so it works for any key,
        such as an old run from a project you no longer watch."""
        return build_graph(self.deps_for(key, ConsoleTracker()), self.saver)

    # ---- looking at a waiting run ----

    async def waiting(self, key: str) -> Waiting:
        saved = await self.graph_for(key).aget_state(thread_config(key))
        service = saved.values.get("triage", {}).get("service", "")
        pr = saved.values.get("pr")
        if pr:
            pr = PullRequest.model_validate(
                {k: v for k, v in pr.items() if k in PullRequest.model_fields}
            )
        return Waiting(gate_waiting(saved.next), service, pr or None)

    async def resume(self, key: str, answer: GateAnswer) -> None:
        await resume_tracked(self.graph_for(key), self.state, key, answer)

    def check_ready_for_jira(self) -> None:
        """Refuse to put stub results on real tickets."""
        missing = []
        if not {"triage", "rca"} <= set(self.shared_llms):
            missing.append("real models (ADLC_MODELS=anthropic or openai)")
        reports = any(s.accept_reports for s in self.config.services.values())
        if self.errors is None and not reports:
            missing.append("an error source (SENTRY_AUTH_TOKEN)")
        if self.config.mode == "full" and (self.fixer() is None or self.prs is None):
            missing.append("a sandbox_image, or set mode: rca_only")
        if missing:
            raise SetupError("with a real Jira these are needed: " + "; ".join(missing))


def jira_mode(settings: Settings) -> str:
    """How to reach Jira: "mcp", "cookie", "pat", or "" for no Jira. JIRA_AUTH is the switch."""
    if not settings.jira_url:
        return ""
    has_token = bool(settings.jira_email and settings.jira_api_token)
    mode = settings.jira_auth or ("mcp" if has_token else "pat" if settings.jira_pat else "")
    needed = {"mcp": has_token, "cookie": settings.jira_cookie, "pat": settings.jira_pat}
    if mode and not needed[mode]:
        names = {"mcp": "JIRA_EMAIL and JIRA_API_TOKEN", "cookie": "JIRA_COOKIE", "pat": "JIRA_PAT"}
        raise SetupError(f"JIRA_AUTH={mode} needs {names[mode]} in .env")
    return mode


@asynccontextmanager
async def open_harness(
    url: str, settings: Settings, tickets: Path | None = None
) -> AsyncIterator[Harness]:
    config = configured(settings)
    engine = create_async_engine(url)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    async with AsyncExitStack() as stack:
        stack.push_async_callback(engine.dispose)
        async with sessions() as session:  # local mode: one organisation
            org = await get_or_create_org(session, "local", "Local")
            await session.commit()
        saver = await stack.enter_async_context(open_saver(url))
        memory = await stack.enter_async_context(open_memory(url, str(org.id)))

        recorder: Recorder = PostgresRecorder(sessions, org.id)
        if settings.langfuse_host and settings.langfuse_public_key and settings.langfuse_secret_key:
            client = await stack.enter_async_context(
                trace_client(
                    settings.langfuse_host,
                    settings.langfuse_public_key.get_secret_value(),
                    settings.langfuse_secret_key.get_secret_value(),
                )
            )
            recorder = TracingRecorder(recorder, client, str(org.id))

        harness = Harness(
            config, settings, engine, sessions, org.id, IntakeState(sessions, org.id),
            saver, memory, recorder, tracker=None,
        )  # fmt: skip

        tickets = tickets or (Path(settings.adlc_tickets) if settings.adlc_tickets else None)
        if tickets is not None:
            harness.tracker = FileTracker(
                tickets, config.tracker.ready_status, config.labels.intake
            )
        elif mode := jira_mode(settings):
            url = settings.jira_url or ""
            watch = (config.tracker.project, config.tracker.ready_status, config.labels.intake)
            if mode == "mcp":
                token = settings.jira_api_token.get_secret_value()  # type: ignore[union-attr]
                call = mcp_call(settings.jira_email or "", token)
                harness.tracker = JiraMCPTracker(call, urlsplit(url).netloc, *watch)
            elif mode == "cookie":
                cookie = settings.jira_cookie.get_secret_value()  # type: ignore[union-attr]
                http = await stack.enter_async_context(make_cookie_client(url, cookie))
                cloud = urlsplit(url).netloc.endswith(".atlassian.net")
                harness.tracker = (JiraCloudTracker if cloud else JiraDCTracker)(http, *watch)
            else:  # Jira Data Center with a Personal Access Token
                pat = settings.jira_pat.get_secret_value()  # type: ignore[union-attr]
                http = await stack.enter_async_context(jira_client(url, pat))
                harness.tracker = JiraDCTracker(http, *watch)
            harness.is_jira = True

        harness.shared_llms = build_llms(config, settings)
        if settings.adlc_scenario:
            folder = Path(settings.adlc_scenario)
            harness.errors = FixtureErrorSource(folder)
            logs = FixtureLogSource(folder)
            harness.error_logs, harness.log_search = logs, logs
        else:
            if settings.sentry_auth_token:
                http = await stack.enter_async_context(
                    sentry.make_client(SENTRY_URL, settings.sentry_auth_token.get_secret_value())
                )
                harness.errors = sentry.SentryErrorSource(http)
            index = next(
                (s.error_source.project for s in config.services.values()
                 if s.error_source.kind == "elastic"), None
            )  # fmt: skip
            if settings.elastic_url and settings.elastic_api_key and index:
                http = await stack.enter_async_context(
                    elastic.make_client(
                        settings.elastic_url, settings.elastic_api_key.get_secret_value()
                    )
                )
                source = elastic.ElasticLogSource(http, index)
                harness.error_logs, harness.log_search = source, source
            elif harness.errors is not None:
                harness.error_logs = NoLogs()

        if harness.fixer() is not None:
            local = LocalPRs(Path(settings.adlc_prs) if settings.adlc_prs else V2 / "prs")
            if config.pull_requests == "local":
                harness.prs = local
            else:
                if settings.github_token is None:
                    raise SetupError("pull_requests: github needs GITHUB_TOKEN in .env")
                token = settings.github_token.get_secret_value()
                http = await stack.enter_async_context(github.make_client(token))
                remote = github.GitHubPRs(http, config, token, local)
                harness.prs, harness.watcher = remote, remote
        yield harness

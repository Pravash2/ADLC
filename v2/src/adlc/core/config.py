"""config/adlc.yaml, typed. Money is Decimal, never float.

No field here has a default unless the YAML may leave it out: the file is the one source of truth.
"""

import sys
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Literal, Self

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

# src/adlc/core/config.py -> parents[3] is v2/
DEFAULT_PATH = Path(__file__).resolve().parents[3] / "config" / "adlc.yaml"


RunMode = Literal["rca_only", "full"]


class Strict(BaseModel):
    """Base for every config block."""

    model_config = ConfigDict(extra="forbid")


class Prices(Strict):
    """USD per 1M tokens."""

    input: Decimal
    cache_write: Decimal = Decimal("0")
    cache_read: Decimal = Decimal("0")
    output: Decimal


class ModelConfig(Strict):
    provider: Literal["mock", "bedrock", "anthropic", "openai"]
    model: str
    max_tokens: int
    prices: Prices
    effort: Literal["low", "medium", "high"] | None = None  # how hard Claude thinks


class Caps(Strict):
    rca_steps: int
    rca_usd: Decimal
    rca_minutes: int
    fix_steps: int
    fix_attempts: int
    fix_usd: Decimal
    fix_minutes: int
    run_usd: Decimal
    day_usd: Decimal
    max_concurrent_runs: int

    @model_validator(mode="after")
    def stages_fit_run_cap(self) -> Self:
        if self.rca_usd + self.fix_usd > self.run_usd:
            raise ValueError("rca_usd + fix_usd is more than run_usd")
        return self


class DiffRules(Strict):
    max_files: int
    max_lines: int
    blocked: list[str]


class Labels(Strict):
    intake: str
    picked: str
    rca_ready: str
    rca_approved: str  # a human's answer to Gate 1, as a label
    rca_rejected: str
    rca_revise: str
    pr_open: str
    exited: str


class TrackerConfig(Strict):
    """Which tickets the agent may touch, and how often it looks."""

    project: str  # ticket keys must start with "<project>-"
    bot_user: str = "agent"  # the harness's own user: it can never approve
    ready_status: str = "ready-for-agent"
    done_status: str = "Done"  # where a merged fix moves the ticket
    poll_seconds: int = 60


class ErrorSource(Strict):
    """Where a service's production errors come from."""

    kind: Literal["sentry", "elastic"]
    project: str


class Service(Strict):
    """One app the harness can fix."""

    repo: str
    repo_path: Path  # your local clone
    target_branch: str
    release_tag_pattern: str
    error_source: ErrorSource
    # Set both for a repo that is not the default Python one; its own commands are then used.
    toolchain: Literal["python", "node"] | None = None  # see fix/toolchains.py
    sandbox_image: Annotated[str, Field(pattern=r"^sha256:[0-9a-f]{64}$")] | None = None
    test_command: Annotated[list[str], Field(min_length=1)]
    lint_command: list[str]
    typecheck_command: list[str]
    blocked_paths: list[str]
    approvers: list[str]
    profile: str = ""  # build and style rules, if the repo has no CLAUDE.md
    mode: RunMode | None = None  # None means: use the global mode
    # True: a ticket with no error id is worked from what it says, on the target branch
    accept_reports: bool = False

    @model_validator(mode="after")
    def toolchain_needs_an_image(self) -> Self:
        if self.toolchain and not self.sandbox_image:
            raise ValueError(f"toolchain {self.toolchain!r} also needs its own sandbox_image")
        return self


class PromptModule(Strict):
    """Extra advice for the root-cause prompt for one class of bug (step 5.7)."""

    version: Annotated[int, Field(ge=1)]  # bump it on every wording change
    text: Annotated[str, Field(min_length=1)]


class AdlcConfig(Strict):
    mode: RunMode
    models: dict[Literal["triage", "rca", "fix"], ModelConfig]
    caps: Caps
    diff: DiffRules
    labels: Labels
    tracker: TrackerConfig
    approvers: list[str]
    gate_timeout_days: Annotated[int, Field(ge=1)] = 14  # then a parked run is closed
    test_command: list[str]
    lint_command: list[str]
    network_tests: list[str] = Field(default_factory=list)  # skipped in the box
    pull_requests: Literal["local", "github"] = "local"  # local: files in v2/prs/
    gitleaks: Path | None = None  # the program, relative to v2/. None: only our own patterns
    sandbox_image: Annotated[str, Field(pattern=r"^sha256:[0-9a-f]{64}$")] | None = None
    services: dict[str, Service]
    prompt_modules: dict[str, PromptModule] = Field(default_factory=dict)  # bug class -> module
    # Ready-made alternatives to `models`: ADLC_MODELS=openai (or use_models:) picks one.
    model_sets: dict[str, dict[Literal["triage", "rca", "fix"], ModelConfig]] = Field(
        default_factory=dict
    )
    use_models: str = ""  # "": use `models` as written

    @model_validator(mode="after")
    def pick_models(self) -> Self:
        if self.use_models:
            if self.use_models not in self.model_sets:
                raise ValueError(f"use_models: there is no model set called {self.use_models!r}")
            self.models = self.model_sets[self.use_models]
        return self

    def with_models(self, name: str) -> Self:
        """This config with another model set. "" keeps it; an unknown name is a ValueError."""
        if not name:
            return self
        if name not in self.model_sets:
            raise ValueError(f"there is no model set called {name!r}")
        return self.model_copy(update={"models": self.model_sets[name]})

    def commands(self, python: str = sys.executable) -> dict[str, list[str]]:
        """The only commands a sandbox may run: keys "tests" and "lint"."""

        def fill(command: list[str]) -> list[str]:
            return [part.replace("{python}", python) for part in command]

        return {"tests": fill(self.test_command), "lint": fill(self.lint_command)}

    def find_service(self, name: str) -> Service | None:
        """None means triage named an unknown service: the ticket is handed back."""
        return self.services.get(name)

    def mode_for(self, name: str) -> RunMode:
        """The service's own mode, else the global one. Unknown name: KeyError."""
        return self.services[name].mode or self.mode


def load_config(path: Path = DEFAULT_PATH) -> AdlcConfig:
    """Read and validate the YAML file."""
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    return AdlcConfig.model_validate(raw)

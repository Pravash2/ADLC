"""Shared enums from docs/data-model.md. StrEnum: members ARE strings (like a TS string enum)."""

from enum import StrEnum


class Stage(StrEnum):
    plan = "plan"
    design = "design"
    build = "build"
    test = "test"
    release = "release"
    monitor = "monitor"
    fix = "fix"


class WorkItemStatus(StrEnum):
    queued = "queued"
    running = "running"
    waiting_approval = "waiting_approval"
    blocked = "blocked"
    done = "done"
    failed = "failed"
    cancelled = "cancelled"


class RunStatus(StrEnum):
    queued = "queued"
    running = "running"
    succeeded = "succeeded"
    failed = "failed"
    cancelled = "cancelled"
    stopped_limit = "stopped_limit"


class ArtifactKind(StrEnum):
    spec = "spec"
    design_spec = "design_spec"
    pr = "pr"
    test_report = "test_report"
    eval_report = "eval_report"
    triage = "triage"
    # added for the bug harness
    evidence_pack = "evidence_pack"
    rca = "rca"
    diff = "diff"
    test_log = "test_log"
    transcript = "transcript"


class Gate(StrEnum):
    spec = "spec"
    design = "design"
    rca = "rca"  # the harness's first gate
    merge = "merge"
    release = "release"


class Decision(StrEnum):
    approved = "approved"
    rejected = "rejected"
    changes_requested = "changes_requested"


class Role(StrEnum):
    admin = "admin"
    approver = "approver"
    viewer = "viewer"


class ActorType(StrEnum):
    user = "user"
    agent = "agent"
    system = "system"
    webhook = "webhook"

"""Triage: the policy (what to do with the model's facts), the prompt, and helpers."""

from collections.abc import Collection
from dataclasses import dataclass
from typing import Any

from adlc.core.models import Ticket, Triage
from adlc.llm.types import Message
from adlc.privacy.defang import SYSTEM_RULE
from adlc.privacy.redact import redact_text
from adlc.privacy.safe import safe_for_model

MAX_DESCRIPTION = 4000  # characters of ticket description we send; a pasted log can be huge


def triage_exit(triage: Triage, known_services: Collection[str]) -> str | None:
    """Return the exit reason (a key of EXITS) if the run must stop here, else None.

    The model only reports facts. This function is the policy, so it can be tested and
    changed without touching a prompt. A prompt or answer-quality bug does NOT stop the run
    here: it still gets an RCA, and post_rca decides the run ends there (rca_only).
    """
    # TODO(pravash): check, in this order, and return the first that applies:
    #   1. the model says it is a native crash          -> "native_crash"
    #   2. the model says it is a visual-only bug       -> "visual_only"
    #   3. it is not a code bug (bug_class is not "code"), or the model says we cannot
    #      handle it, or the service is not one of known_services -> "not_code_bug"
    #   Otherwise return None (go on to evidence).
    #   — hint: three `if` blocks and `return None`; the third joins three conditions with
    #     `or`; `x not in known_services` for the service test
    if triage.native_crash:
        return "native_crash"
    if triage.visual_only:
        return "visual_only"
    if triage.bug_class != "code" or not triage.can_handle or triage.service not in known_services:
        return "not_code_bug"
    return None


@dataclass(frozen=True)
class TriageRequest:
    """Everything llm.complete_json needs for the triage call."""

    system: str
    messages: list[Message]
    schema: dict[str, Any]


def build_triage_request(
    ticket: Ticket, services: Collection[str], nonce: str | None = None
) -> TriageRequest:
    """The system prompt, the one user message and the JSON schema for triage.

    The ticket is outsider text: it goes only in the user message, redacted and wrapped, and
    never into the system prompt.
    """
    description = redact_text(ticket.description)  # redact BEFORE cutting
    if len(description) > MAX_DESCRIPTION:
        description = description[:MAX_DESCRIPTION] + " ...[truncated]"
    payload = {
        "summary": ticket.summary,
        "description": description,
        "labels": ticket.labels,
        "error_id": ticket.error_id,
    }
    system = "\n".join(
        [
            "You are the triage step of a production-bug harness.",
            "Read the ticket and answer with ONE JSON object that follows the schema. "
            "Output JSON only.",
            "",
            SYSTEM_RULE,
            "",
            f"Known services: {', '.join(sorted(services))}.",
            "Set service to exactly one of them. If the ticket fits none, pick the closest "
            "and set can_handle to false.",
            "",
            "bug_class: code, config, data, infra or unknown.",
            "can_handle: true only if a code change in that service could fix it.",
            "native_crash: true if the crash is in Swift, Objective-C, Kotlin or Java frames.",
            "visual_only: true if it is only how something looks or is laid out. Wrong or "
            "unwanted words in a message are not visual: a unit test can prove them fixed.",
            "prompt_bug: true if the assistant's prompt or answer quality is the problem, "
            "not code logic.",
            "reason: one short sentence.",
        ]
    )
    return TriageRequest(
        system=system,
        messages=[Message(role="user", content=safe_for_model(payload, nonce))],
        schema=Triage.model_json_schema(),
    )

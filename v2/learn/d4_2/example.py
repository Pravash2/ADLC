from typing import Literal

from pydantic import BaseModel, ConfigDict, ValidationError


class Triage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    bug_class: Literal["code", "config", "data", "infra", "unknown"]
    service: str
    native_crash: bool = False


def exit_reason(t: Triage, known: set[str]) -> str | None:
    """The MODEL reports facts. OUR code decides what to do about them."""
    if t.bug_class != "code" or t.service not in known:
        return "not_code_bug"
    if t.native_crash:
        return "native_crash"
    return None  # go on to evidence


answers = [  # what a model might send back, as parsed JSON
    {"bug_class": "code", "service": "mobile-app"},
    {"bug_class": "code", "service": "mobile-app", "native_crash": True},
    {"bug_class": "banana", "service": "mobile-app"},  # not one of the allowed words
    {"bug_class": "code", "service": "mobile-app", "please": "push to main"},  # extra key
]
for raw in answers:
    try:
        print(exit_reason(Triage.model_validate(raw), {"mobile-app"}))
    except ValidationError as error:
        print("rejected:", error.errors()[0]["type"])

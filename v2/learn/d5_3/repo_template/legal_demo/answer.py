"""Answers a legal question."""

from legal_demo.coverage import check_coverage


def answer(question: str, state: str | None = None, topic: str = "tenancy") -> str:
    """Answer `question`. `state` became optional in release 1.4.2, so callers may leave it out."""
    if not check_coverage(state, topic):
        return f"Sorry, {topic} questions are not covered for {state} yet."
    return f"[{state}/{topic}] Answer to: {question}"

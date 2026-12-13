"""The real root_cause node: run the agent, settle its answer, save it, decide what is next.

    pack -> prompt -> agent loop (tools) -> parse (one retry) -> ground -> save -> exit or go on

The decisions live in adlc.rca.run (settle_rca, rca_exit). This file is the glue that fetches
the evidence, builds the tools and the budget, and writes the results down.
"""

from contextlib import AsyncExitStack
from decimal import Decimal
from typing import Any

from adlc.agent.context import (
    MAX_CONTEXT_TOKENS,
    MAX_OUTPUT_TOKENS,
    compact,
    pack_messages,
)
from adlc.agent.loop import StopReason, Tool, run_loop, sent_chars
from adlc.core.cost import Budget, BudgetExceeded, Deadline, worst_case
from adlc.core.enums import ArtifactKind
from adlc.core.models import EvidencePack, RootCause, Ticket, Triage
from adlc.graph.effects import make_key, once
from adlc.graph.state import Deps, State
from adlc.graph.trace import call_note
from adlc.llm.types import Message, Usage
from adlc.rca.comment import format_rca
from adlc.rca.grounding import Grounding, ground_from_repo
from adlc.rca.prompt import (
    QUESTION,
    REPORT_QUESTION,
    build_system,
    hint_message,
    memory_message,
    module_note,
    pick_module,
)
from adlc.rca.run import Settled, rca_exit, settle_rca
from adlc.rca.symbols import FindReferences, FindSymbol, serena_backend
from adlc.rca.tools import rca_tools

LOW_CONFIDENCE_CLOSING = (
    "Confidence is low, so no fix was tried. A person should take it from here."
)


async def investigate(deps: Deps, state: State) -> dict[str, Any]:
    """Run the RCA agent for this ticket and return the graph's state update."""
    cfg = deps.config
    llm = deps.llms["rca"]
    key = Ticket.model_validate(state["ticket"]).key
    triage = Triage.model_validate(state["triage"])
    repo = cfg.services[triage.service].repo_path.expanduser()
    pack = EvidencePack.model_validate(await deps.recorder.load(state["evidence_ref"]))

    model = cfg.models["rca"]
    max_tokens = min(model.max_tokens, MAX_OUTPUT_TOKENS)
    module = pick_module(cfg.prompt_modules, triage.bug_class)
    system = build_system(module)
    messages = pack_messages(pack, REPORT_QUESTION if pack.report else QUESTION)
    if hint := state.get("hint"):  # a revision: after the cache point, so the prefix is unchanged
        messages.append(Message(role="user", content=hint_message(hint)))
    if deps.memory is not None:  # after the cache point too: the pack's bytes stay the same
        past = await deps.memory.similar(triage.service, state.get("signature", ""))
        notes = await deps.memory.notes(triage.service)
        if past or notes:
            messages.append(Message(role="user", content=memory_message(past, notes)))
    budget = Budget.from_state(cfg.caps, state.get("spent"))

    async with AsyncExitStack() as stack:
        tools: list[Tool] = [
            *rca_tools(repo, pack.base_sha, deps.log_search, pack.event.first_seen)
        ]
        if deps.use_serena:
            backend = await stack.enter_async_context(serena_backend(repo, pack.base_sha))
            tools += [FindSymbol(backend), FindReferences(backend)]

        loop = await run_loop(
            llm=llm,
            key="rca",
            stage="rca",
            system=system,
            messages=messages,
            tools=tools,
            prices=model.prices,
            budget=budget,
            deadline=Deadline("rca", cfg.caps.rca_minutes),
            max_steps=cfg.caps.rca_steps,
            max_tokens=max_tokens,
            prepare=compact,
            max_context_tokens=MAX_CONTEXT_TOKENS,
        )
        usage: Usage = loop.usage
        cost: Decimal = loop.cost

        async def retry(prompt: str) -> str:
            """The one second chance for an invalid answer: a model call, paid like any other."""
            nonlocal usage, cost
            history = compact([*loop.messages, Message(role="user", content=prompt)])
            # The same tools as before: the history holds tool calls, which need their schemas.
            specs = [t.spec for t in tools]
            budget.check(
                "rca", worst_case(sent_chars(system, history, specs), max_tokens, model.prices)
            )
            reply = await llm.step("rca", system, history, specs, max_tokens)
            cost += budget.charge("rca", reply.usage, model.prices)
            usage = usage + reply.usage
            return reply.text

        async def ground(rca: RootCause) -> Grounding:
            return await ground_from_repo(rca, pack, repo)

        try:
            settled = await settle_rca(loop.stop, loop.text, retry, ground)
        except BudgetExceeded:  # the retry did not fit in the budget
            settled = Settled(None, StopReason.budget)

    update: dict[str, Any] = {
        "spent": budget.to_state(),
        "call": call_note(model.model, usage, cost),
        "rca_stop": settled.stop.value,
    }
    if note := module_note(triage.bug_class, module):
        update["prompt_module"] = note
    if settled.dropped:
        update["rca_dropped"] = settled.dropped
    transcript = {
        "system": system,
        "messages": [
            m.model_dump(mode="json", exclude={"provider_blocks"}) for m in loop.messages[2:]
        ],
    }
    await deps.recorder.artifact(key, ArtifactKind.transcript, transcript)

    exit_reason = rca_exit(settled)
    if settled.rca is not None:
        await deps.recorder.artifact(key, ArtifactKind.rca, settled.rca.model_dump())
        update["rca"] = settled.rca.model_dump()
        if exit_reason == "low_confidence":  # post what we have: a person can still use it
            body = format_rca(settled.rca, LOW_CONFIDENCE_CLOSING)
            await once(
                deps.effects,
                make_key(key, "root_cause", "comment", state.get("revisions", 0)),
                lambda: deps.tracker.comment(key, body),
            )
    if exit_reason is not None:
        update["exit_reason"] = exit_reason
        if settled.rca is None and settled.dropped:
            update["exit_detail"] = "Dropped: " + "; ".join(settled.dropped)
    return update

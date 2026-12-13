import uuid
from typing import Any

from langgraph.types import Command

from adlc.core.config import load_config
from adlc.fakes import MemoryRecorder
from adlc.graph.build import build_graph
from adlc.graph.checkpoint import open_saver, psycopg_url
from adlc.graph.state import Deps
from tests import conftest

TICKET = {"key": "BUG-2", "summary": "crash", "status": "ready-for-agent"}


def test_psycopg_url_drops_only_the_driver_and_keeps_the_password() -> None:
    url = "postgresql+asyncpg://adlc:s3cret@localhost:5434/adlc"
    assert psycopg_url(url) == "postgresql://adlc:s3cret@localhost:5434/adlc"


async def test_run_survives_a_restart_at_gate_1() -> None:
    url = conftest.test_database_url()
    thread: Any = {"configurable": {"thread_id": f"BUG-2-{uuid.uuid4()}"}}

    recorder = MemoryRecorder()  # stands in for the database: it outlives the "crash"

    # process 1: run until the graph waits at Gate 1, then "crash" (the connection closes)
    async with open_saver(url) as saver:
        app = build_graph(Deps(config=load_config(), llms={}, recorder=recorder), saver)
        await app.ainvoke({"ticket": TICKET}, thread)
        assert (await app.aget_state(thread)).next == ("gate_rca",)

    # process 2: a brand new connection, a brand new graph, a brand new Deps
    deps = Deps(config=load_config(), llms={}, recorder=recorder)
    async with open_saver(url) as saver:
        app = build_graph(deps, saver)
        assert (await app.aget_state(thread)).next == ("gate_rca",)
        await app.ainvoke(Command(resume={"approve": True}), thread)
        final = await app.ainvoke(Command(resume={"merged": True}), thread)

    assert final["outcome"] == "merged"
    assert "claim" not in deps.log  # the early nodes were not run again
    assert "fix" in deps.log

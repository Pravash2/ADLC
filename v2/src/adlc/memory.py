"""What the agent remembers between runs. (step 9.3)

LangGraph's Store is a small key-value table with namespaces; the checkpointer remembers one
run, the store remembers across runs. Our namespace is (org, service).

Only a MERGED fix becomes memory: a person accepted both the cause and the change. A rejected or
unfinished root cause never gets in, or one wrong guess would be repeated for ever. Everything
is redacted on the way in, and a person can delete any entry.

No embeddings: a past bug is "similar" when it has the same error signature.
"""

from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from langgraph.store.base import BaseStore
from langgraph.store.postgres.aio import AsyncPostgresStore

from adlc.core.models import RootCause
from adlc.graph.checkpoint import psycopg_url
from adlc.privacy.redact import redact_data, redact_text

SIMILAR_LIMIT = 3
LOOK_AT = 50


@dataclass
class Memory:
    store: BaseStore
    org: str
    clock: Callable[[], datetime] = lambda: datetime.now(UTC)

    def _space(self, service: str, kind: str) -> tuple[str, str, str]:
        return (self.org, service, kind)

    async def remember(
        self, service: str, ticket: str, signature: str, rca: RootCause, pr_url: str = ""
    ) -> None:
        """Keyed by the ticket, so doing it twice writes one entry."""
        entry = {
            "ticket": ticket,
            "error_signature": signature,
            "cause": rca.summary,
            "fix": rca.fix_plan,
            "files": rca.files_to_change,
            "pr": pr_url,
            "when": self.clock().isoformat(),
        }
        await self.store.aput(self._space(service, "fixes"), ticket, redact_data(entry))

    async def similar(self, service: str, signature: str) -> list[dict[str, Any]]:
        """The newest few merged fixes of this same error."""
        if not signature:
            return []
        found = await self.store.asearch(
            self._space(service, "fixes"),
            filter={"error_signature": signature},
            limit=LOOK_AT,
        )
        values = sorted((i.value for i in found), key=lambda v: v["when"], reverse=True)
        return values[:SIMILAR_LIMIT]

    async def add_note(self, service: str, note_id: str, text: str) -> None:
        """A note a person wrote about a service."""
        await self.store.aput(self._space(service, "notes"), note_id, {"note": redact_text(text)})

    async def notes(self, service: str) -> list[str]:
        found = await self.store.asearch(self._space(service, "notes"), limit=LOOK_AT)
        return [item.value["note"] for item in sorted(found, key=lambda i: i.key)]

    async def entries(self, service: str) -> list[tuple[str, str, dict[str, Any]]]:
        """(kind, id, value) of everything remembered about a service."""
        out = []
        for kind in ("notes", "fixes"):
            found = await self.store.asearch(self._space(service, kind), limit=LOOK_AT * 4)
            out += [(kind, i.key, i.value) for i in sorted(found, key=lambda i: i.key)]
        return out

    async def forget(self, service: str, entry_id: str) -> bool:
        """Delete one entry, whichever kind it is. False if there is no such id."""
        gone = False
        for kind in ("notes", "fixes"):
            space = self._space(service, kind)
            if await self.store.aget(space, entry_id) is not None:
                await self.store.adelete(space, entry_id)
                gone = True
        return gone


@asynccontextmanager
async def open_memory(database_url: str, org: str) -> AsyncIterator[Memory]:
    async with AsyncPostgresStore.from_conn_string(psycopg_url(database_url)) as store:
        await store.setup()
        yield Memory(store, org)

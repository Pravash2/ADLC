"""The only way the graph writes to the ticket system.

The agent may comment, add or remove labels, and move a ticket's status. It may not touch
any other ticket, and it must stop the moment a human removes the intake label (the kill
switch). The ticket is read again before EVERY write, so a removal is noticed at once.

The guard has the same write methods as the Tracker, so it can stand in for one.
"""

from adlc.ports import Tracker, WriteRefused

MAX_COMMENT = 30_000  # Jira refuses comments over about 32,767 characters


class GuardError(Exception):
    """A write the guard refuses."""


class KillSwitch(GuardError, WriteRefused):
    """The intake label is gone. The run ends cleanly and writes nothing more."""


class TrackerGuard:
    def __init__(self, tracker: Tracker, key: str, intake_label: str, project: str) -> None:
        if not key.startswith(f"{project}-"):
            raise GuardError(f"{key} is not in project {project}")
        self._tracker = tracker
        self._key = key
        self._label = intake_label

    async def _check(self, key: str) -> None:
        """Raise GuardError unless a write to `key` is allowed right now."""
        # TODO(pravash): two rules, in this order:
        #   1. `key` must be this run's ticket (self._key), else GuardError naming both keys
        #   2. read the ticket again with self._tracker.get(key); it must still carry
        #      self._label, else GuardError saying the label is gone
        #   — hint: the labels are on the Ticket you get back: ticket.labels
        if self._key != key:
            raise GuardError(f"run for {self._key} tried to write to {key}")
        ticket = await self._tracker.get(key)
        if self._label not in ticket.labels:
            raise KillSwitch(f"{key} no longer has the {self._label} label")

    async def comment(self, key: str, body: str) -> None:
        await self._check(key)
        await self._tracker.comment(key, body[:MAX_COMMENT])

    async def add_label(self, key: str, label: str) -> None:
        await self._check(key)
        await self._tracker.add_label(key, label)

    async def remove_label(self, key: str, label: str) -> None:
        # TODO(pravash): the same two lines as add_label, calling the tracker's remove_label
        await self._check(key)
        await self._tracker.remove_label(key, label)

    async def transition(self, key: str, status: str) -> None:
        # TODO(pravash): check first, then call the tracker's transition
        await self._check(key)
        await self._tracker.transition(key, status)

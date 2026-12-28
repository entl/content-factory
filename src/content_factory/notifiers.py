"""The ways the owner is told about decisions, such as Telegram or the UI."""

import logging
from collections.abc import Callable, Sequence
from typing import Protocol

from content_factory.storage.records import Decision

_log = logging.getLogger(__name__)


class Notifier(Protocol):
    """One way the owner is told about decisions.

    Every method is called after the change is saved. `repeated` may be the first
    a notifier hears of a decision, and the same decision may be announced more
    than once. An implementation limits its own waiting time: the caller waits
    for it.
    """

    def new(self, decision: Decision) -> None: ...

    def repeated(self, decision: Decision) -> None: ...

    def settled(self, decision: Decision) -> None: ...


class Notifiers:
    """Tells every notifier, whether or not the others fail.

    Each method returns True when there was someone to tell and all were told.
    """

    def __init__(self, notifiers: Sequence[Notifier]) -> None:
        self._notifiers = tuple(notifiers)

    def new(self, decision: Decision) -> bool:
        return self._tell("new", decision, lambda each: each.new(decision))

    def repeated(self, decision: Decision) -> bool:
        return self._tell("repeated", decision, lambda each: each.repeated(decision))

    def settled(self, decision: Decision) -> bool:
        return self._tell("settled", decision, lambda each: each.settled(decision))

    def _tell(
        self, event: str, decision: Decision, announce: Callable[[Notifier], None]
    ) -> bool:
        delivered = bool(self._notifiers)
        for notifier in self._notifiers:
            try:
                announce(notifier)
            except Exception as error:  # noqa: BLE001 - one must not stop the rest
                delivered = False
                # Never the message or traceback: a URL in them can hold a token.
                _log.error(
                    "%s failed on decision %d, event %s: %s",
                    type(notifier).__name__,
                    decision.id,
                    event,
                    type(error).__name__,
                )
        return delivered

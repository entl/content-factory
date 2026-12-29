"""A check that runs again and again on a thread of its own, beside `serve`."""

import logging
import threading
from collections.abc import Callable
from types import TracebackType
from typing import Protocol, Self

CHECK_SECONDS = 60
# Longer waits are a hanging drive or notice, which must not keep `serve` open.
_STOP_SECONDS = 5
_log = logging.getLogger(__name__)


class Stopped(Exception):
    """`serve` is ending, in the middle of a check's work."""


def checkpoint_of(stop: threading.Event) -> Callable[[], None]:
    """What long work calls between two steps, to end when `stop` is set."""

    def checkpoint() -> None:
        if stop.is_set():
            raise Stopped

    return checkpoint


class Check(Protocol):
    def run(self) -> None:
        """Do what is due now."""
        ...


class BackgroundLoop:
    """Checks from entering its block until it is left."""

    def __init__(self, check: Check, stop: threading.Event, subject: str) -> None:
        """Setting `stop` must make a running check raise `Stopped`. `subject`
        names the check in the log.
        """
        self._check = check
        self._stop = stop
        self._subject = subject
        self._thread = threading.Thread(target=self._repeat, daemon=True)

    def __enter__(self) -> Self:
        self._thread.start()
        return self

    def __exit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self._stop.set()
        self._thread.join(_STOP_SECONDS)

    def _repeat(self) -> None:
        while not self._stop.is_set():
            try:
                self._check.run()
            except Stopped:
                return
            # The thread must live on to try again.
            except Exception as error:  # noqa: BLE001
                _log.warning(
                    "the %s check failed: %s", self._subject, type(error).__name__
                )
            self._stop.wait(CHECK_SECONDS)

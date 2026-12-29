"""What the analysis needs from outside."""

from collections.abc import Callable, Mapping, Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol

from content_factory.trends.batch import TrendWrite
from content_factory.trends.model import TrendListing

# Why a result is refused, or None when it can be used.
ResultCheck = Callable[[Any], str | None]


class TrendMemory(Protocol):
    def listing(self) -> TrendListing: ...

    def check(self, writes: Sequence[TrendWrite]) -> None:
        """Raises `TrendError` when the writes cannot be made."""
        ...

    def changing(
        self,
    ) -> AbstractContextManager[Callable[[Sequence[TrendWrite]], None]]:
        """Hold the trends' lock and give the way to write them as a whole.

        Raises `TrendsBusy`.
        """
        ...


@dataclass(frozen=True)
class Brief:
    """What one analysis is to do."""

    instructions: str  # the owner's; blank when there are none
    # By source, the time of the newest collection that was read before.
    read_until: Mapping[str, datetime]


@dataclass(frozen=True)
class Research:
    result: Any  # in the form of `result.RESULT_SCHEMA`
    read_until: Mapping[str, datetime]  # by source, what this one read up to


class Researcher(Protocol):
    def research(self, brief: Brief, check: ResultCheck) -> Research:
        """A result that `check` passed.

        Raises `PlanReached`, `InvalidAgentResult` when there is no usable
        result, also after a second attempt, and `StepFailed`.
        """
        ...

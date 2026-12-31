"""What the analysis needs from outside."""

from collections.abc import Callable, Mapping, Sequence
from collections.abc import Set as AbstractSet
from contextlib import AbstractContextManager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Protocol

from content_factory.analysis.idea_rules import KeptDesign, KeptIdea, KnownIdea
from content_factory.storage.records import DesignEntryStatus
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


class IdeaMemory(Protocol):
    def ideas(self) -> Sequence[KnownIdea]:
        """Every idea the factory has, oldest first."""
        ...

    def is_taken(self, slug: str) -> bool:
        """Whether an idea or a file has the slug."""
        ...

    def save(self, idea: KeptIdea) -> None:
        """Save it as the researcher's; saving it again changes nothing."""
        ...


@dataclass(frozen=True)
class KnownDesign:
    """An entry of the design library, without its instructions or kit."""

    design_id: str
    name: str
    description: str | None
    status: DesignEntryStatus
    pictures: tuple[Path, ...]


class DesignMemory(Protocol):
    def known(self) -> Sequence[KnownDesign]: ...

    def names_in_use(self) -> AbstractSet[str]:
        """Those of every entry, archived ones included."""
        ...

    def proposed_waiting(self) -> int:
        """How many of the researcher's proposed designs wait."""
        ...

    def new_id(self, name: str, reserved: Sequence[str]) -> str:
        """An id for a design of that name, which nothing else has."""
        ...

    def save(self, design: KeptDesign) -> None:
        """Save it as the researcher's proposal, with its reference pictures;
        saving it again changes nothing.
        """
        ...


@dataclass(frozen=True)
class IdeaRequest:
    """What one analysis is told about ideas and the design library."""

    room: int  # how many more ideas may be saved
    design_room: int  # how many more designs may be proposed
    library: tuple[KnownDesign, ...]
    own_ideas: Mapping[str, str]  # the researcher's earlier ones: text by slug


@dataclass(frozen=True)
class Brief:
    """What one analysis is to do."""

    instructions: str  # the owner's; blank when there are none
    # By source, the time of the newest collection that was read before.
    read_until: Mapping[str, datetime]
    ideas: IdeaRequest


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

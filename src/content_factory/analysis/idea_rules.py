"""Which of the researcher's ideas are kept, and how many may wait."""

from collections.abc import Callable, Mapping, Sequence
from collections.abc import Set as AbstractSet
from dataclasses import asdict, dataclass
from itertools import count
from typing import Any

from content_factory.analysis.closeness import too_close
from content_factory.analysis.idea_document import idea_document
from content_factory.analysis.proposals import IdeaProposal
from content_factory.slugs import readable_slug
from content_factory.storage.records import IdeaOrigin, IdeaStatus, SerialStatus
from content_factory.trends.identity import identity


@dataclass(frozen=True)
class KnownIdea:
    """An idea the factory has already."""

    slug: str
    origin: IdeaOrigin
    status: IdeaStatus
    serial_status: SerialStatus | None  # None: no serial yet
    text: str | None  # None: its file is missing or unreadable


@dataclass(frozen=True)
class KeptIdea:
    """An idea as it is to be saved."""

    slug: str
    text: str

    def to_json(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_json(cls, saved: Mapping[str, Any]) -> "KeptIdea":
        return cls(saved["slug"], saved["text"])


@dataclass(frozen=True)
class LeftOut:
    place: int  # in the result, from 1
    reason: str  # never any of the idea's text


def waiting_count(ideas: Sequence[KnownIdea]) -> int:
    """The researcher's ideas that the owner has not taken into production yet."""
    return sum(
        each.origin == "researcher"
        and (
            each.status == "inbox"
            or (each.status == "started" and each.serial_status == "vision")
        )
        for each in ideas
    )


@dataclass(frozen=True)
class Admission:
    """What an analysis's ideas are checked against."""

    analysis_id: int
    trends: Mapping[str, str]  # the names of the linkable ones, by identity
    designs: AbstractSet[str]  # the usable ids
    earlier: Sequence[str]  # the texts of the earlier ideas
    room: int  # how many more may be saved
    is_taken: Callable[[str], bool]  # whether a slug is in use

    def admit(
        self, proposals: Sequence[IdeaProposal]
    ) -> tuple[tuple[KeptIdea, ...], tuple[LeftOut, ...]]:
        """In the order returned; a kept one counts as earlier for the next."""
        kept: list[KeptIdea] = []
        left_out: list[LeftOut] = []
        for place, proposal in enumerate(proposals, start=1):
            earlier = [*self.earlier, *(each.text for each in kept)]
            reason = self._objection(proposal, earlier, len(kept))
            if reason is None:
                names = dict.fromkeys(self.trends[identity(n)] for n in proposal.trends)
                text = idea_document(proposal, tuple(names))
                kept.append(KeptIdea(self._slug(proposal, place), text))
            else:
                left_out.append(LeftOut(place, reason))
        return tuple(kept), tuple(left_out)

    def _objection(
        self, proposal: IdeaProposal, earlier: Sequence[str], kept: int
    ) -> str | None:
        if any(identity(name) not in self.trends for name in proposal.trends):
            return "a linked trend is missing, archived or not rising or peak"
        if isinstance(proposal.design, str) and proposal.design not in self.designs:
            return "its design is not usable"
        if any(too_close(proposal.inspiration, text) for text in earlier):
            return "it is too close to an earlier idea"
        if kept >= self.room:
            return "the limit of waiting ideas is reached"
        return None

    def _slug(self, proposal: IdeaProposal, place: int) -> str:
        """It ends in `-r`, so it never equals the slug of an idea from the API."""
        words = readable_slug(proposal.inspiration, fallback="idea")
        base = f"{words}-a{self.analysis_id}-{place}"
        slug = f"{base}-r"
        # An existing file is never overwritten: another name is taken instead.
        for number in count(2):
            if not self.is_taken(slug):
                break
            slug = f"{base}-{number}-r"
        return slug

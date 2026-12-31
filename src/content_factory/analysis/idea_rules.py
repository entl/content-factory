"""Which of the researcher's ideas and proposed designs are kept, and how many of
each may wait.
"""

from collections.abc import Callable, Mapping, Sequence
from collections.abc import Set as AbstractSet
from dataclasses import asdict, dataclass, field
from itertools import count
from typing import Any

from content_factory.analysis.closeness import too_close
from content_factory.analysis.idea_document import idea_document
from content_factory.analysis.proposals import DesignProposal, IdeaProposal
from content_factory.design_library.rules import is_name_taken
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
class KeptDesign:
    """A proposed design as it is to be saved."""

    design_id: str
    name: str
    description: str
    brief: Any  # a design brief as JSON

    def to_json(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_json(cls, saved: Mapping[str, Any]) -> "KeptDesign":
        return cls(
            saved["design_id"], saved["name"], saved["description"], saved["brief"]
        )


@dataclass(frozen=True)
class LeftOut:
    what: str  # "idea" or "design"
    place: int  # in its list of the result, from 1
    reason: str  # never any of the text


@dataclass(frozen=True)
class Kept:
    """What of an analysis's proposals is to be saved."""

    ideas: tuple[KeptIdea, ...] = ()
    designs: tuple[KeptDesign, ...] = ()
    left_out: tuple[LeftOut, ...] = ()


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
    """What an analysis's ideas and proposed designs are checked against."""

    analysis_id: int
    trends: Mapping[str, str]  # the names of the linkable ones, by identity
    designs: AbstractSet[str]  # the ids an idea may name
    names: AbstractSet[str]  # the design names in use, archived ones included
    earlier: Sequence[str]  # the texts of the earlier ideas
    room: int  # how many more ideas may be saved
    design_room: int  # how many more designs may be proposed
    is_taken: Callable[[str], bool]  # whether an idea's slug is in use
    new_design_id: Callable[[str, Sequence[str]], str]  # from a name, not these

    def admit(
        self,
        ideas: Sequence[IdeaProposal],
        designs: Sequence[DesignProposal],
    ) -> Kept:
        """Ideas first, in the order returned; what is kept counts for the next.

        A design that comes with an idea is kept only with it.
        """
        draft = _Draft()
        for place, proposal in enumerate(ideas, start=1):
            self._admit_idea(draft, place, proposal)
        for place, design in enumerate(designs, start=1):
            reason = self._trend_objection(design.trends) or self._design_objection(
                draft, design
            )
            if reason is None:
                self._keep_design(draft, design)
            else:
                draft.left_out.append(LeftOut("design", place, reason))
        return Kept(tuple(draft.ideas), tuple(draft.designs), tuple(draft.left_out))

    def _admit_idea(self, draft: "_Draft", place: int, proposal: IdeaProposal) -> None:
        reason = self._idea_objection(draft, proposal)
        if reason is not None:
            draft.left_out.append(LeftOut("idea", place, reason))
            return
        design_id = (
            proposal.design
            if isinstance(proposal.design, str)
            else self._keep_design(draft, proposal.design)
        )
        names = dict.fromkeys(self.trends[identity(n)] for n in proposal.trends)
        text = idea_document(proposal, tuple(names), design_id)
        draft.ideas.append(KeptIdea(self._slug(proposal, place), text))

    def _idea_objection(self, draft: "_Draft", proposal: IdeaProposal) -> str | None:
        reason = self._trend_objection(proposal.trends)
        if reason is not None:
            return reason
        earlier = [*self.earlier, *(each.text for each in draft.ideas)]
        if any(too_close(proposal.inspiration, text) for text in earlier):
            return "it is too close to an earlier idea"
        if len(draft.ideas) >= self.room:
            return "the limit of waiting ideas is reached"
        if isinstance(proposal.design, str):
            return (
                None if proposal.design in self.designs else "its design is not usable"
            )
        return self._design_objection(draft, proposal.design)

    def _trend_objection(self, names: Sequence[str]) -> str | None:
        if any(identity(name) not in self.trends for name in names):
            return "a linked trend is missing, archived or not rising or peak"
        return None

    def _design_objection(self, draft: "_Draft", design: DesignProposal) -> str | None:
        used = [*self.names, *(each.name for each in draft.designs)]
        if is_name_taken(design.name, used):
            return "its design's name is in use"
        if len(draft.designs) >= self.design_room:
            return "the limit of waiting proposed designs is reached"
        return None

    def _keep_design(self, draft: "_Draft", design: DesignProposal) -> str:
        design_id = self.new_design_id(
            design.name, [each.design_id for each in draft.designs]
        )
        draft.designs.append(
            KeptDesign(design_id, design.name, design.description, asdict(design.brief))
        )
        return design_id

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


@dataclass
class _Draft:
    ideas: list[KeptIdea] = field(default_factory=list)
    designs: list[KeptDesign] = field(default_factory=list)
    left_out: list[LeftOut] = field(default_factory=list)

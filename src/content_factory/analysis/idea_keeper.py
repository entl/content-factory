"""What an analysis does about ideas: asks for them, checks and saves them."""

import logging
from collections.abc import Mapping, Sequence

from content_factory.analysis.idea_rules import Admission, KeptIdea, waiting_count
from content_factory.analysis.ports import (
    IdeaMemory,
    IdeaRequest,
    UsableDesigns,
)
from content_factory.analysis.proposals import IdeaProposal

MAX_OWN_IDEAS_SHOWN = 50

_log = logging.getLogger(__name__)


class IdeaKeeper:
    def __init__(
        self, memory: IdeaMemory, designs: UsableDesigns, max_waiting: int
    ) -> None:
        self._memory = memory
        self._designs = designs
        self._max_waiting = max_waiting

    def request(self) -> IdeaRequest:
        ideas = self._memory.ideas()
        own = [
            (each.slug, each.text)
            for each in ideas
            if each.origin == "researcher" and each.text is not None
        ]
        return IdeaRequest(
            room=max(0, self._max_waiting - waiting_count(ideas)),
            designs=self._design_ids(),
            own_ideas=dict(own[-MAX_OWN_IDEAS_SHOWN:]),
        )

    def choose(
        self,
        analysis_id: int,
        proposals: Sequence[IdeaProposal],
        trends: Mapping[str, str],
    ) -> tuple[KeptIdea, ...]:
        """`trends` are those an idea may link: names by identity."""
        ideas = self._memory.ideas()
        admission = Admission(
            analysis_id=analysis_id,
            trends=trends,
            designs=frozenset(self._design_ids()),
            earlier=tuple(each.text for each in ideas if each.text is not None),
            room=max(0, self._max_waiting - waiting_count(ideas)),
            is_taken=self._memory.is_taken,
        )
        kept, left_out = admission.admit(proposals)
        for each in left_out:
            _log.warning("idea %d is left out: %s", each.place, each.reason)
        return kept

    def save(self, ideas: Sequence[KeptIdea]) -> None:
        """Saving an idea again changes nothing."""
        for idea in ideas:
            self._memory.save(idea)

    def _design_ids(self) -> tuple[str, ...]:
        return tuple(each.folder.name for each in self._designs.survey().available)

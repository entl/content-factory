"""What an analysis does about ideas and proposed designs: asks for them, checks
and saves them.
"""

import logging
from collections.abc import Mapping, Sequence

from content_factory.analysis.idea_rules import Admission, Kept, waiting_count
from content_factory.analysis.ports import (
    DesignMemory,
    IdeaMemory,
    IdeaRequest,
)
from content_factory.analysis.proposals import DesignProposal, IdeaProposal

MAX_OWN_IDEAS_SHOWN = 50

_log = logging.getLogger(__name__)


class IdeaKeeper:
    def __init__(
        self,
        memory: IdeaMemory,
        designs: DesignMemory,
        max_waiting: int,
        max_proposed: int,
    ) -> None:
        self._memory = memory
        self._designs = designs
        self._max_waiting = max_waiting
        self._max_proposed = max_proposed

    def request(self) -> IdeaRequest:
        ideas = self._memory.ideas()
        own = [
            (each.slug, each.text)
            for each in ideas
            if each.origin == "researcher" and each.text is not None
        ]
        return IdeaRequest(
            room=max(0, self._max_waiting - waiting_count(ideas)),
            design_room=self._design_room(),
            library=tuple(self._designs.known()),
            own_ideas=dict(own[-MAX_OWN_IDEAS_SHOWN:]),
        )

    def choose(
        self,
        analysis_id: int,
        proposals: Sequence[IdeaProposal],
        designs: Sequence[DesignProposal],
        trends: Mapping[str, str],
    ) -> Kept:
        """`trends` are those an idea may link: names by identity."""
        ideas = self._memory.ideas()
        admission = Admission(
            analysis_id=analysis_id,
            trends=trends,
            designs=frozenset(
                each.design_id
                for each in self._designs.known()
                if each.status != "archived"
            ),
            names=self._designs.names_in_use(),
            earlier=tuple(each.text for each in ideas if each.text is not None),
            room=max(0, self._max_waiting - waiting_count(ideas)),
            design_room=self._design_room(),
            is_taken=self._memory.is_taken,
            new_design_id=self._designs.new_id,
        )
        kept = admission.admit(proposals, designs)
        for each in kept.left_out:
            _log.warning("%s %d is left out: %s", each.what, each.place, each.reason)
        return kept

    def save(self, kept: Kept) -> None:
        """Designs first, as ideas name them. Saving again changes nothing."""
        for design in kept.designs:
            self._designs.save(design)
        for idea in kept.ideas:
            self._memory.save(idea)

    def _design_room(self) -> int:
        return max(0, self._max_proposed - self._designs.proposed_waiting())

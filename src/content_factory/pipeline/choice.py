"""Which work goes next (docs/spec.md section 3, "Priority when work competes")."""

from collections.abc import Sequence
from dataclasses import dataclass
from enum import IntEnum


class Level(IntEnum):
    EPISODE_IN_PROGRESS = 1
    NEXT_EPISODE = 2
    NEW_VISION = 3  # with the safety check before it
    FEEDBACK = 4  # not built yet
    EXTRA_RESEARCH = 5  # not built yet


@dataclass(frozen=True)
class Candidate:
    idea_id: int
    level: Level
    age: int  # the serial's id, or the idea's before it has one: older is lower
    from_researcher: bool = False  # the owner's new visions go first


def choose(candidates: Sequence[Candidate]) -> Candidate | None:
    return min(
        candidates,
        key=lambda each: (each.level, each.from_researcher, each.age),
        default=None,
    )

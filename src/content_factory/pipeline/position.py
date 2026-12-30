"""Where the work of one idea stands. This is the whole state of its graph."""

from collections.abc import Mapping
from dataclasses import asdict, dataclass, field, replace
from enum import StrEnum
from typing import Any, Self

from content_factory.storage.records import Step


class Node(StrEnum):
    """What is done next, one node of the graph each."""

    SAFETY_CHECK = "safety_check"
    VISION = "vision"
    SCRIPT = "script"
    VOICE = "voice"
    MEDIA = "media"  # SFX and animation, at the same time
    POST_PRODUCTION = "post_production"
    FINAL_REVIEW = "final_review"
    PUBLISHING = "publishing"
    ASK = "ask"  # open the decision
    ANSWER = "answer"  # act on the owner's answer
    DESIGN = "design"  # wait for the design job, and act on how it ended
    END = "end"


class Piece(StrEnum):
    """One of the two parts of the media node; the value names its step."""

    SFX = "sfx"
    ANIMATION = "animation"


class Question(StrEnum):
    """The kinds of question the owner is asked (docs/spec.md section 6)."""

    SAFETY = "safety"
    VISION = "vision"
    SCRIPT = "script"
    TAKE = "take"
    VIDEO = "video"
    PURCHASE = "purchase"
    DRAFT = "draft"
    FAILURE = "failure"


@dataclass(frozen=True)
class Asking:
    """The question that the step run `step_run_id` raised."""

    step_run_id: int
    question: Question
    step: Step
    happened: str
    requests: tuple[str, ...] = ()  # the paid requests with an unknown outcome

    @classmethod
    def from_state(cls, state: Mapping[str, Any]) -> Self:
        return cls(
            state["step_run_id"],
            Question(state["question"]),
            state["step"],
            state["happened"],
            tuple(state["requests"]),
        )


@dataclass(frozen=True)
class Position:
    """Ids, counters and short feedback only: plain JSON values when saved."""

    idea_id: int
    next: Node = Node.SAFETY_CHECK
    episode: int = 0  # the number of the episode at work; 0 before the first
    episodes: int = 0  # how many the vision plans
    rounds: Mapping[str, int] = field(default_factory=dict)  # finished, by step
    script_rounds: int = 0  # scripts the director rejected
    retakes: int = 0
    fix_rounds: int = 0
    take: int = 1  # the number of the voice take
    redo: tuple[Piece, ...] = ()  # what the media node still has to make
    feedback: str = ""  # for the step that repeats earlier work
    rebuy: tuple[str, ...] = ()  # paid requests the owner allowed to buy again
    send_again: bool = False  # the owner wants the draft sent once more
    asking: Asking | None = None

    def round_of(self, step: Step) -> int:
        """The round the step is in, or starts next."""
        return self.rounds.get(step, 0) + 1

    def after(self, step: Step) -> "Position":
        """The step has used up its current round."""
        return replace(self, rounds={**self.rounds, step: self.round_of(step)})

    def next_episode(self) -> "Position":
        """The start of the next episode, or the end after the last one."""
        if self.episode >= self.episodes:
            return Position(self.idea_id, Node.END, self.episode, self.episodes)
        return Position(self.idea_id, Node.SCRIPT, self.episode + 1, self.episodes)

    def to_state(self) -> dict[str, Any]:
        state = asdict(self)
        state["next"] = str(self.next)
        state["rounds"] = dict(self.rounds)
        state["redo"] = [str(piece) for piece in self.redo]
        state["rebuy"] = list(self.rebuy)
        if state["asking"] is not None:
            state["asking"]["question"] = str(state["asking"]["question"])
            state["asking"]["requests"] = list(state["asking"]["requests"])
        return state

    @classmethod
    def from_state(cls, state: Mapping[str, Any]) -> Self:
        asking = state["asking"]
        return cls(
            **{
                **state,
                "next": Node(state["next"]),
                "redo": tuple(Piece(piece) for piece in state["redo"]),
                "rebuy": tuple(state["rebuy"]),
                "asking": None if asking is None else Asking.from_state(asking),
            }
        )

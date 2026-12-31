"""The owner's answers: what each does to the work (docs/spec.md section 6)."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from enum import Enum, auto
from typing import Any

from content_factory.pipeline.position import Node, Position, Question
from content_factory.pipeline.rules import ALL_PIECES, run_again
from content_factory.storage.records import Verdict


class Effect(Enum):
    """What an answer changes besides the position."""

    NONE = auto()
    START_PRODUCTION = auto()  # the serial starts and its episodes are created
    APPROVE_EPISODE = auto()
    RECORD_DRAFT = auto()  # the draft is treated as sent
    DROP = auto()  # this and later episodes, or the serial or idea without one


@dataclass(frozen=True)
class Answered:
    position: Position
    effect: Effect = Effect.NONE


_Change = Callable[[Position], Answered]


def _go(node: Node, **changes: Any) -> _Change:
    return lambda position: Answered(replace(position, next=node, **changes))


def _again(position: Position) -> Answered:
    assert position.asking is not None
    return Answered(run_again(position, position.asking.step))


def _start_production(position: Position) -> Answered:
    return Answered(position.next_episode(), Effect.START_PRODUCTION)


def _accept_video(position: Position) -> Answered:
    return Answered(replace(position, next=Node.PUBLISHING), Effect.APPROVE_EPISODE)


def _treat_as_sent(position: Position) -> Answered:
    return Answered(position.next_episode(), Effect.RECORD_DRAFT)


def _allow_rebuy(position: Position) -> Answered:
    assert position.asking is not None
    return _again(replace(position, rebuy=position.asking.requests))


def _another_take(position: Position) -> Answered:
    return _go(Node.VOICE, take=position.take + 1)(position)


@dataclass(frozen=True)
class _Row:
    """One question's answers, in words for the owner and as changes."""

    approve_text: str
    approve: _Change
    changes_text: str
    request_changes: _Change


_TABLE: Mapping[Question, _Row] = {
    Question.SAFETY: _Row(
        "go on to the vision",
        _go(Node.VISION, feedback=""),
        "check again with your instructions",
        _go(Node.SAFETY_CHECK),
    ),
    Question.VISION: _Row(
        "start production",
        _start_production,
        "a new vision with your instructions, then ask again",
        _go(Node.VISION),
    ),
    Question.SCRIPT: _Row(
        "accept the script as it is",
        _go(Node.VOICE, feedback=""),
        "a new set of 3 script rounds with your instructions",
        _go(Node.SCRIPT, script_rounds=0),
    ),
    Question.TAKE: _Row(
        "accept the take",
        _go(Node.MEDIA, redo=ALL_PIECES, feedback=""),
        "one more take with your instructions",
        _another_take,
    ),
    Question.VIDEO: _Row(
        "accept the video as it is",
        _accept_video,
        "a new set of 2 fix rounds: redo SFX, animation and post-production "
        "with your instructions",
        _go(Node.MEDIA, redo=ALL_PIECES, fix_rounds=0),
    ),
    Question.PURCHASE: _Row(
        "buy that request again, which may charge you twice",
        _allow_rebuy,
        "run the step again with your instructions, without buying that request",
        _again,
    ),
    Question.DRAFT: _Row(
        "treat the draft as sent and send nothing",
        _treat_as_sent,
        "send the draft again",
        _go(Node.PUBLISHING, send_again=True),
    ),
    Question.FAILURE: _Row(
        "run the step again",
        _again,
        "run the step again with your instructions",
        _again,
    ),
}


def apply(position: Position, answer: Verdict, instructions: str) -> Answered:
    """The position has a question that `answer` is about."""
    assert position.asking is not None
    row = _TABLE[position.asking.question]
    if answer == "reject":
        return Answered(replace(position, next=Node.END, asking=None), Effect.DROP)
    if answer == "approve":
        change = row.approve(position)
    else:
        # A permission to buy again does not outlive a request for changes.
        changed = replace(position, feedback=instructions, rebuy=())
        change = row.request_changes(changed)
    return replace(change, position=replace(change.position, asking=None))


def explain(position: Position, note: str = "") -> str:
    """The reason of the decision: what happened and what each answer will do.

    `note` is added to what happened.
    """
    assert position.asking is not None
    row = _TABLE[position.asking.question]
    if position.episode:
        reject = "drop this episode and the later ones"
    elif position.asking.step == "safety_check":
        reject = "drop the idea"
    else:
        reject = "drop the serial"
    approve = row.approve_text
    # Only the final check asks about a video from this step, so it failed.
    if (
        position.asking.question is Question.VIDEO
        and position.asking.step == "post_production"
    ):
        approve = "send it as a draft although it failed the automatic checks"
    happened = "\n".join(text for text in (position.asking.happened, note) if text)
    return (
        f"{happened}\n"
        f"Approve: {approve}.\n"
        f"Request changes: {row.changes_text}.\n"
        f"Reject: {reject}."
    )

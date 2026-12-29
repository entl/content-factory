"""Where the work goes after a step: the order, the rounds and the limits.

Pure functions of a position and a saved outcome, so that replaying a step that
was already saved leads to the same place.
"""

from collections.abc import Mapping
from dataclasses import dataclass, replace

from content_factory.pipeline.outcome import Outcome, Verdict
from content_factory.pipeline.position import Asking, Node, Piece, Position, Question
from content_factory.storage.records import Step

MAX_SCRIPT_ROUNDS = 3
MAX_RETAKES = 1
MAX_FIX_ROUNDS = 2
ALL_PIECES = (Piece.SFX, Piece.ANIMATION)
# Which failed piece of the media node is acted on first.
_URGENCY = {Verdict.FAILED: 0, Verdict.UNKNOWN: 1}

_NODES: Mapping[Step, Node] = {
    "safety_check": Node.SAFETY_CHECK,
    "vision": Node.VISION,
    "script": Node.SCRIPT,
    "voice": Node.VOICE,
    "sfx": Node.MEDIA,
    "animation": Node.MEDIA,
    "post_production": Node.POST_PRODUCTION,
    "final_review": Node.FINAL_REVIEW,
    "publishing": Node.PUBLISHING,
}


@dataclass(frozen=True)
class Finished:
    """A finished step run, as far as the order of work needs it."""

    step_run_id: int
    outcome: Outcome


def after_step(position: Position, step: Step, run: Finished) -> Position:
    """For every step but SFX and animation, which `after_media` joins."""
    outcome = run.outcome
    position = position.after(step)
    if step == "publishing":
        # The owner's "send again" is used up by the round that had it.
        position = replace(position, send_again=False)
    ask = _Question(position, step, run)
    if outcome.verdict is Verdict.FAILED:
        return ask(Question.FAILURE, f"The step failed: {outcome.reason}")
    if step == "safety_check":
        if outcome.verdict is Verdict.DONE:
            # What the safety check was told is not for the director.
            return replace(position, next=Node.VISION, feedback="")
        return ask(Question.SAFETY, f"The safety check failed: {outcome.reason}")
    if step == "vision":
        position = replace(position, episodes=outcome.episodes, feedback="")
        return _Question(position, step, run)(
            Question.VISION, f"The vision of {outcome.episodes} episodes is ready."
        )
    if step == "script":
        return _after_script(position, outcome, ask)
    if step == "voice":
        return _after_voice(position, outcome, ask)
    if step == "post_production":
        if outcome.verdict is Verdict.DONE:
            return _go(position, Node.FINAL_REVIEW)
        return _fix(position, outcome, ask, Node.POST_PRODUCTION)
    if step == "final_review":
        return _after_review(position, outcome, ask)
    if outcome.verdict is Verdict.UNKNOWN:
        return ask(
            Question.DRAFT,
            f"It is unknown whether the draft was sent: {outcome.reason}",
        )
    return position.next_episode()


def after_media(position: Position, runs: Mapping[Piece, Finished | None]) -> Position:
    """`runs` has each piece of `position.redo`; None is one that waits."""
    finished = {piece: run for piece, run in runs.items() if run is not None}
    for piece, run in finished.items():
        if run.outcome.verdict is Verdict.DONE:
            position = position.after(piece.value)
            if piece is Piece.SFX:
                # The owner's permission to buy again is used up.
                position = replace(position, rebuy=())
    left = tuple(
        piece
        for piece in position.redo
        if piece not in finished or finished[piece].outcome.verdict is not Verdict.DONE
    )
    position = replace(position, redo=left)
    failed = [(piece, run) for piece, run in finished.items() if piece in left]
    # A question first: a wait for the plan can be long, and asking costs none.
    failed.sort(key=lambda each: _URGENCY.get(each[1].outcome.verdict, len(_URGENCY)))
    if failed and (
        failed[0][1].outcome.verdict is Verdict.FAILED or len(finished) == len(runs)
    ):
        piece, run = failed[0]
        position = position.after(piece.value)
        ask = _Question(position, piece.value, run)
        if run.outcome.verdict is Verdict.FAILED:
            return ask(Question.FAILURE, f"The step failed: {run.outcome.reason}")
        # Not a fix: it uses no round, and the other piece's run stays saved.
        if run.outcome.verdict is Verdict.UNKNOWN:
            return ask(
                Question.PURCHASE,
                "A sound request may or may not have been paid for: "
                f"{run.outcome.reason}",
            )
        return _fix(position, run.outcome, ask, Node.MEDIA)
    if left:
        return _go(position, Node.MEDIA)
    return _go(position, Node.POST_PRODUCTION)


@dataclass(frozen=True)
class _Question:
    position: Position
    step: Step
    run: Finished

    def __call__(self, question: Question, happened: str) -> Position:
        asking = Asking(
            self.run.step_run_id,
            question,
            self.step,
            happened,
            self.run.outcome.requests,
        )
        return replace(self.position, next=Node.ASK, asking=asking)


def _go(position: Position, node: Node) -> Position:
    return replace(position, next=node)


def _after_script(position: Position, outcome: Outcome, ask: _Question) -> Position:
    if outcome.verdict is Verdict.DONE:
        return replace(position, next=Node.VOICE, feedback="")
    if outcome.verdict is Verdict.DOUBT:
        return ask(Question.SCRIPT, f"The director doubts the script: {outcome.reason}")
    rejected = position.script_rounds + 1
    position = replace(position, script_rounds=rejected, feedback=outcome.reason)
    if rejected < MAX_SCRIPT_ROUNDS:
        return _go(position, Node.SCRIPT)
    return _Question(position, ask.step, ask.run)(
        Question.SCRIPT,
        f"The script was not approved in {rejected} rounds: {outcome.reason}",
    )


def _after_voice(position: Position, outcome: Outcome, ask: _Question) -> Position:
    if outcome.verdict is Verdict.UNKNOWN:
        return ask(
            Question.PURCHASE,
            f"A voice request may or may not have been paid for: {outcome.reason}",
        )
    if outcome.verdict is Verdict.DONE:
        return replace(
            position, next=Node.MEDIA, redo=ALL_PIECES, feedback="", rebuy=()
        )
    position = replace(position, feedback=outcome.reason, rebuy=())
    if position.retakes < MAX_RETAKES:
        return replace(
            position,
            next=Node.VOICE,
            retakes=position.retakes + 1,
            take=position.take + 1,
        )
    return _Question(position, ask.step, ask.run)(
        Question.TAKE, f"The second take is still not good: {outcome.reason}"
    )


def _after_review(position: Position, outcome: Outcome, ask: _Question) -> Position:
    if outcome.verdict is Verdict.DONE:
        return replace(position, next=Node.PUBLISHING, feedback="")
    if outcome.verdict is Verdict.DOUBT:
        return ask(Question.VIDEO, f"The director doubts the video: {outcome.reason}")
    if outcome.redo == "post_production":
        return _fix(position, outcome, ask, Node.POST_PRODUCTION)
    assert outcome.redo is not None
    position = replace(position, redo=(Piece(outcome.redo),))
    return _fix(position, outcome, _Question(position, ask.step, ask.run), Node.MEDIA)


def _fix(
    position: Position, outcome: Outcome, ask: _Question, back_to: Node
) -> Position:
    """Use a fix round, or ask the owner when there is none left."""
    if position.fix_rounds < MAX_FIX_ROUNDS:
        return replace(
            position,
            next=back_to,
            fix_rounds=position.fix_rounds + 1,
            feedback=outcome.reason,
        )
    used = f"All {MAX_FIX_ROUNDS} fix rounds are used up: {outcome.reason}"
    kind = Question.VIDEO if outcome.verdict is Verdict.FIX_VIDEO else Question.FAILURE
    return _Question(replace(position, feedback=outcome.reason), ask.step, ask.run)(
        kind, used
    )


def run_again(position: Position, step: Step) -> Position:
    return replace(position, next=_NODES[step], asking=None)

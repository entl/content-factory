"""What has happened in a run, and the rules on rounds."""

from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum

MAX_SCRIPT_ROUNDS = 3
MAX_FIX_ROUNDS = 2


class Stage(StrEnum):
    """The unit of work that is done next, in the order of the production line."""

    VISION = "vision"
    SCRIPT = "script"
    SCRIPT_REVIEW = "script_review"
    VOICE = "voice"
    SFX = "sfx"
    ANIMATION = "animation"
    POST_PRODUCTION = "post_production"
    RENDER = "render"
    CHECKS = "checks"
    FINAL_REVIEW = "final_review"


class Outcome(StrEnum):
    """How the latest invocation ended."""

    APPROVED = "approved"
    STOPPED = "stopped"
    PAUSED = "paused"
    DECLINED = "declined"
    FAILED = "failed"


@dataclass
class Wait:
    """A pause for the Claude plan."""

    step: str
    started_at: str
    resets_at: str | None
    reset_text: str | None
    resumed_at: str | None = None


@dataclass
class Render:
    seconds: float | None  # None: the process was killed, so it is unknown
    succeeded: bool


@dataclass(frozen=True)
class CheckRecord:
    id: str
    status: str
    measured: float | str | None
    message: str


def _now() -> str:
    return datetime.now(UTC).isoformat()


@dataclass
class RunState:
    run_id: str
    idea: str
    started_at: str
    stage: Stage = Stage.VISION
    outcome: Outcome | None = None
    reason: str = ""
    feedback: str = ""  # for the step that repeats earlier work
    script_rounds: int = 0  # scripts that got a verdict
    fix_rounds: int = 0  # video fix rounds started
    voice_rows: list[str] = field(default_factory=list)  # keys ever quoted
    rendering: str | None = None  # the name of a render with no result yet
    renders: list[Render] = field(default_factory=list)
    waits: list[Wait] = field(default_factory=list)
    checks: list[CheckRecord] = field(default_factory=list)

    @classmethod
    def new(cls, run_id: str, idea: str) -> "RunState":
        return cls(run_id, idea, _now())

    @property
    def finished(self) -> bool:
        """Approved or finally stopped: nothing is left to run."""
        return self.outcome in (Outcome.APPROVED, Outcome.STOPPED)

    def move_to(self, stage: Stage) -> None:
        self.stage = stage

    def approve_script(self) -> None:
        self.script_rounds += 1
        self.feedback = ""
        self.move_to(Stage.VOICE)

    def reject_script(self, feedback: str) -> None:
        self.script_rounds += 1
        if self.script_rounds >= MAX_SCRIPT_ROUNDS:
            self.stop(
                f"the script was not approved in {MAX_SCRIPT_ROUNDS} rounds: {feedback}"
            )
            return
        self.feedback = feedback
        self.move_to(Stage.SCRIPT)

    def fix_video(self, feedback: str) -> None:
        if self.fix_rounds >= MAX_FIX_ROUNDS:
            self.stop(
                f"the video was not approved after {MAX_FIX_ROUNDS} fix rounds: "
                f"{feedback}"
            )
            return
        self.fix_rounds += 1
        self.feedback = feedback
        self.move_to(Stage.ANIMATION)

    def stop(self, reason: str) -> None:
        self.end(Outcome.STOPPED, reason)

    def approve(self) -> None:
        self.end(Outcome.APPROVED, "")

    def end(self, outcome: Outcome, reason: str) -> None:
        self.outcome = outcome
        self.reason = reason

    def pause(self, reason: str, resets_at: datetime | None, text: str | None) -> None:
        self.end(Outcome.PAUSED, reason)
        reset = None if resets_at is None else resets_at.isoformat()
        self.waits.append(Wait(self.stage, _now(), reset, text))

    def resume(self) -> None:
        """Forget how the last invocation ended and close an open wait."""
        self.outcome = None
        self.reason = ""
        for wait in self.waits:
            if wait.resumed_at is None:
                wait.resumed_at = _now()

    def remember_voice_rows(self, rows: frozenset[str]) -> None:
        self.voice_rows = sorted(rows.union(self.voice_rows))

    def begin_render(self, name: str) -> None:
        self.rendering = name

    def end_render(self, seconds: float | None, succeeded: bool) -> None:
        self.rendering = None
        self.renders.append(Render(seconds, succeeded))

    def cancel_render(self) -> None:
        """The program never started, so there was no render."""
        self.rendering = None

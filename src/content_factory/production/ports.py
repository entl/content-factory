"""What the production line needs from outside, and how an invocation can end."""

from collections.abc import Set as AbstractSet
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol

from content_factory.production.episode import Design, EpisodePaths
from content_factory.production.roles import Role
from content_factory.production.state import CheckRecord, RunState


class StepFailed(Exception):
    """A step did not finish. It stays open and is repeated by the next run."""


class InvalidAgentResult(StepFailed):
    """The role gave no valid result, also after its second attempt."""


class Declined(Exception):
    """The owner did not agree to a purchase. The message says why not."""


class PlanReached(Exception):
    """The Claude plan is used up for now."""

    def __init__(
        self, message: str, resets_at: datetime | None, reset_text: str | None
    ) -> None:
        super().__init__(message)
        self.resets_at = resets_at
        self.reset_text = reset_text


class Agent(Protocol):
    def run(self, role: Role, task: str, result_schema: dict[str, Any]) -> Any:
        """The role's result. Raises PlanReached or StepFailed."""
        ...


class Quote(Protocol):
    """What a voice take would buy now."""

    @property
    def rows(self) -> frozenset[str]: ...
    @property
    def to_buy(self) -> frozenset[str]: ...
    @property
    def credits(self) -> int: ...
    @property
    def take_credits(self) -> int: ...
    @property
    def unresolved(self) -> tuple[int, ...]: ...
    @property
    def max_credits_per_take(self) -> int: ...
    @property
    def monthly_credits(self) -> int: ...


class VoiceShop(Protocol):
    def quote(self) -> Quote: ...

    def buy(self, approved: AbstractSet[str]) -> None:
        """Buy at most the approved rows and write the voice files."""
        ...


class Owner(Protocol):
    def tell(self, message: str) -> None: ...

    def confirm(self, question: str) -> bool:
        """Raises Declined, saying why, when the owner cannot be asked."""
        ...


@dataclass(frozen=True)
class RenderResult:
    succeeded: bool
    feedback: str = ""  # why it failed


class RenderNotStarted(StepFailed):
    """The render program could not be started."""


class Renderer(Protocol):
    def render(self, paths: EpisodePaths, design: Design, name: str) -> RenderResult:
        """Make the episode's video. Raises RenderNotStarted."""
        ...

    def discard(self, paths: EpisodePaths, name: str) -> None:
        """Remove what an unfinished render left."""
        ...


@dataclass(frozen=True)
class CheckResult:
    passed: bool
    checks: list[CheckRecord]

    def feedback(self, paths: EpisodePaths) -> str:
        """What the next round is told about the checks that failed."""
        failed = "\n".join(
            f"{check.id}: {check.message or check.measured}"
            for check in self.checks
            if check.status == "fail"
        )
        return (
            f"The automatic checks failed. Report: "
            f"{paths.check_folder / 'report.json'}\n{failed}"
        )


class VideoChecker(Protocol):
    def check(self, paths: EpisodePaths) -> CheckResult: ...


class RunStore(Protocol):
    def save(self, state: RunState) -> None: ...

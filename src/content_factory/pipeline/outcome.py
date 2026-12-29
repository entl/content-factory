"""What a finished step run produced, as it is saved in `step_runs.result`."""

from collections.abc import Mapping
from dataclasses import asdict, dataclass
from enum import StrEnum
from typing import Any, Self

from content_factory.storage.records import StepResult

_REASON_LENGTH = 4000  # it goes into the graph state, which holds only short text


def storable(text: str) -> str:
    """The text without what the database cannot hold: NUL and lone surrogates."""
    return text.replace("\x00", "").encode(errors="replace").decode()


class Verdict(StrEnum):
    DONE = "done"  # passed, approved or made
    REJECTED = "rejected"  # the safety check, the script or the take
    DOUBT = "doubt"  # the director wants the owner to judge
    FIX = "fix"  # a failed render or check, with no video to accept
    FIX_VIDEO = "fix_video"  # there is a finished video, and it needs a fix
    UNKNOWN = "unknown"  # a purchase or a draft that may have happened
    FAILED = "failed"  # any other failure


_FAILURES = (Verdict.FIX, Verdict.UNKNOWN, Verdict.FAILED)


@dataclass(frozen=True)
class Outcome:
    verdict: Verdict = Verdict.DONE
    reason: str = ""
    redo: str | None = None  # what the final review wants redone
    requests: tuple[str, ...] = ()  # voice requests with an unknown outcome
    episodes: int = 0  # planned by the vision
    design_id: str | None = None  # chosen by the vision
    post_id: str | None = None  # of a sent draft

    def __post_init__(self) -> None:
        # A reason that cannot be saved would have the step run again and again.
        reason = storable(self.reason)[:_REASON_LENGTH]
        object.__setattr__(self, "reason", reason)

    @property
    def status(self) -> StepResult:
        return "failed" if self.verdict in _FAILURES else "succeeded"

    def to_json(self) -> dict[str, Any]:
        return {**asdict(self), "verdict": str(self.verdict)}

    @classmethod
    def from_json(cls, saved: Mapping[str, Any]) -> Self:
        return cls(
            **{
                **saved,
                "verdict": Verdict(saved["verdict"]),
                "requests": tuple(saved["requests"]),
            }
        )

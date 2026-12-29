"""What the sound producer plans for each sound cue."""

from dataclasses import dataclass

MIN_SECONDS, MAX_SECONDS = 0.5, 30.0


@dataclass(frozen=True)
class LibraryCue:
    row: int
    file: str  # a file name in the sound library


@dataclass(frozen=True)
class MadeCue:
    row: int
    file: str  # made with code, relative to the episode folder


@dataclass(frozen=True)
class FindCue:
    row: int
    query: str  # for a free source
    prompt: str  # for a bought sound
    seconds: float

    def problem(self) -> str | None:
        if not self.query.strip() or not self.prompt.strip():
            return f"rows[{self.row}]: the query or the prompt is blank"
        if not MIN_SECONDS <= self.seconds <= MAX_SECONDS:
            return (
                f"rows[{self.row}]: the length must be {MIN_SECONDS} to "
                f"{MAX_SECONDS} seconds"
            )
        return None


Cue = LibraryCue | MadeCue | FindCue

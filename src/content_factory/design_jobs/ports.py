"""What a design job needs from outside."""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from content_factory.analysis.proposals import DesignBrief
from content_factory.production.episode import Design


class UnusableKit(Exception):
    """The kit fails its check or its demo render. The message says why."""


@dataclass(frozen=True)
class SpecificationRequest:
    brief: DesignBrief
    previous: str  # the DESIGN.md of the round before, blank in the first
    comparison: str  # of that round, blank in the first
    instructions: str  # the owner's, blank without any
    pictures: tuple[Path, ...] = ()  # what the design is to look like


@dataclass(frozen=True)
class KitRequest:
    folder: Path  # the job's, which holds DESIGN.md
    brief: DesignBrief
    comparison: str
    instructions: str
    feedback: str  # why the last kit was rejected, blank without


@dataclass(frozen=True)
class ComparisonRequest:
    brief: DesignBrief
    specification: str
    stills: tuple[Path, ...]
    instructions: str
    pictures: tuple[Path, ...] = ()  # what the design is to look like


class DesignTeam(Protocol):
    """The roles. Each raises `PlanReached`, `StepFailed` or, after a second
    invalid result, `InvalidAgentResult`.
    """

    def specify(self, request: SpecificationRequest) -> str:
        """The text of `DESIGN.md`, with all its sections."""
        ...

    def build_kit(self, request: KitRequest) -> None:
        """Write `kit/`, `render.json` and `demo/` into the job's folder."""
        ...

    def compare(self, request: ComparisonRequest) -> str:
        """The text of `comparison.md`."""
        ...


class DemoStudio(Protocol):
    def film(self, job_id: int, design: Design) -> None:
        """Render the job's demo and keep its stills. Raises `UnusableKit`."""
        ...


class DesignShelf(Protocol):
    """Where a published design is made known, and a proposed one is read."""

    def reference_pictures(self, design_id: str) -> tuple[Path, ...]: ...

    def add_published(
        self, design_id: str, description: str, stills: Sequence[Path]
    ) -> None:
        """Raises `OSError`; adding it again is safe."""
        ...


class DesignNames(Protocol):
    def free_name(self, wanted: str, reserved: Iterable[str]) -> str:
        """`wanted`, numbered when a design or a reserved name has it."""
        ...


class Workshop(DesignNames, Protocol):
    """The folders of the design jobs, and the way into `designs/`."""

    def folder(self, job_id: int) -> Path:
        """Where the kit builder works; it holds nothing the owner was shown."""
        ...

    def write_design(self, job_id: int, specification: str) -> None: ...

    def checked_kit(self, job_id: int) -> Design:
        """The kit as it may be rendered. Raises `UnusableKit`."""
        ...

    def stills(self, job_id: int) -> tuple[Path, ...]: ...

    def shown_stills(self, job_id: int, round_number: int) -> tuple[Path, ...]:
        """The stills of what the owner was shown in the round; may be none."""
        ...

    def material(self, job_id: int, round_number: int) -> str:
        """Where the round's material is, relative to DATA_DIR."""
        ...

    def text_material(self, job_id: int, round_number: int) -> str:
        """Where the round's text for approval is, relative to DATA_DIR."""
        ...

    def show_text(self, job_id: int, round_number: int, specification: str) -> str:
        """Put the text where the owner reads it, and return `text_material`."""
        ...

    def show(
        self, job_id: int, round_number: int, specification: str, comparison: str
    ) -> str:
        """Put together what the owner is shown, and return `material`."""
        ...

    def is_published(self, job_id: int, name: str) -> bool:
        """Whether the job's design was already moved to `designs/<name>`."""
        ...

    def publish(self, job_id: int, name: str, specification: str) -> None:
        """Move the design to `designs/<name>` in one step.

        Raises `StepFailed` when it is incomplete or the name is taken.
        """
        ...

    def clear(self, job_id: int) -> None:
        """Delete the job's working files; what the owner was shown stays."""
        ...

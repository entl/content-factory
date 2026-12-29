"""The readable and JSON reports of the video checks."""

import json
import re
import unicodedata
from dataclasses import asdict, dataclass, field
from typing import Literal

Status = Literal["pass", "fail", "not_verified"]

# The name of a sample frame in `out/check/frames/`.
FRAME_NAME = re.compile(r"shot-\d{2,}-[1-3]\.jpg")


@dataclass(frozen=True)
class Span:
    start: float
    end: float


@dataclass(frozen=True)
class Check:
    id: str
    status: Status
    measured: float | str | None
    expected: str
    at: list[Span] = field(default_factory=list)
    message: str = ""


@dataclass(frozen=True)
class Frame:
    shot: str
    time: float
    path: str


def escape(text: str) -> str:
    """Make control characters visible, so that text cannot forge report lines."""
    return "".join(
        c.encode("unicode_escape").decode("ascii")
        if unicodedata.category(c) in ("Cc", "Cf", "Cs", "Zl", "Zp")
        else c
        for c in text
    )


def to_json(checks: list[Check], frames: list[Frame], passed: bool) -> str:
    report = {
        "passed": passed,
        "checks": [asdict(check) for check in checks],
        "frames": [asdict(frame) for frame in frames],
    }
    return json.dumps(report, indent=2, allow_nan=False) + "\n"


def to_text(checks: list[Check], passed: bool) -> str:
    lines = []
    for check in checks:
        measured = "none" if check.measured is None else str(check.measured)
        lines.append(f"{check.id}: {check.status.replace('_', ' ').upper()}")
        lines.append(f"  measured: {escape(measured)}")
        lines.append(f"  expected: {check.expected}")
        if check.at:
            spans = ", ".join(f"{span.start:.2f}-{span.end:.2f} s" for span in check.at)
            lines.append(f"  at: {spans}")
        if check.message:
            lines.append(f"  {escape(check.message)}")
    unverified = sum(check.status == "not_verified" for check in checks)
    result = "PASSED" if passed else "FAILED"
    noun = "check" if unverified == 1 else "checks"
    lines.append(f"Result: {result} ({unverified} {noun} not verified)")
    return "\n".join(lines) + "\n"

"""The fixed form of the researcher's result, and what each entry may hold."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from typing import Any

from content_factory.analysis.errors import RefusedResult
from content_factory.analysis.proposals import (
    DESIGN_SCHEMA,
    IDEA_SCHEMA,
    DesignProposal,
    IdeaProposal,
    design_proposals,
    idea_proposals,
)
from content_factory.production.schema import object_schema
from content_factory.trends.merge import TrendUpdate
from content_factory.trends.model import (
    Detail,
    Evidence,
    Stage,
    Trend,
    trend_name,
)

MAX_ADDITIONS = 10
MAX_LINES = 10  # of an entry's evidence and of each of its detail sections

_TEXT = {"type": "string"}
_EVIDENCE = object_schema(seen=_TEXT, address=_TEXT, text=_TEXT)
_DETAILS = {
    "type": "object",
    "properties": {
        detail.value: {"type": "array", "items": _TEXT} for detail in Detail
    },
    "additionalProperties": False,
}


def _entry(**more: dict[str, Any]) -> dict[str, Any]:
    schema = object_schema(
        name=_TEXT,
        stage={"type": "string", "enum": [stage.value for stage in Stage]},
        last_seen=_TEXT,
        evidence={"type": "array", "items": _EVIDENCE},
        **more,
    )
    schema["properties"]["details"] = _DETAILS  # optional
    return schema


RESULT_SCHEMA = object_schema(
    updates={"type": "array", "items": _entry(archive={"type": "boolean"})},
    additions={"type": "array", "items": _entry()},
    ideas={"type": "array", "items": IDEA_SCHEMA},
    designs={"type": "array", "items": DESIGN_SCHEMA},
)


@dataclass(frozen=True)
class Update:
    """What the researcher found about an active trend."""

    name: str
    changes: TrendUpdate
    archive: bool


@dataclass(frozen=True)
class Findings:
    updates: tuple[Update, ...]
    additions: tuple[Trend, ...]
    ideas: tuple[IdeaProposal, ...]
    designs: tuple[DesignProposal, ...]


def findings(result: Mapping[str, Any], today: date) -> Findings:
    """The result, which has the form of `RESULT_SCHEMA`, as values.

    Raises `RefusedResult`, and `InvalidTrend` for a value no trend can hold.
    """
    if len(result["additions"]) > MAX_ADDITIONS:
        raise RefusedResult(f"more than {MAX_ADDITIONS} additions")
    updates = tuple(_update(entry, today) for entry in result["updates"])
    additions = tuple(_addition(entry, today) for entry in result["additions"])
    # A result saved before there were ideas or proposed designs has none.
    ideas = idea_proposals(result.get("ideas", []))
    designs = design_proposals(result.get("designs", []))
    return Findings(updates, additions, ideas, designs)


def _update(entry: Mapping[str, Any], today: date) -> Update:
    stage = Stage(entry["stage"])
    if entry["archive"] and stage is not Stage.FADING:
        raise RefusedResult("a trend that is not fading is to be archived")
    changes = TrendUpdate(
        stage,
        _date(entry["last_seen"], today),
        _details(entry),
        _evidence(entry, today),
    )
    # Checked although only its identity is used: the whole result is stored, and
    # an identity passes over characters that the database refuses.
    return Update(trend_name(entry["name"]), changes, entry["archive"])


def _addition(entry: Mapping[str, Any], today: date) -> Trend:
    stage = Stage(entry["stage"])
    if stage is Stage.FADING:
        raise RefusedResult("a fading trend is to be added")
    last_seen = _date(entry["last_seen"], today)
    evidence = _evidence(entry, today)
    return Trend(entry["name"], stage, last_seen, evidence, _details(entry))


def _date(value: str, today: date) -> date:
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        raise RefusedResult("a date is not a real date written YYYY-MM-DD") from None
    if parsed > today:
        raise RefusedResult("a date is in the future")
    return parsed


def _evidence(entry: Mapping[str, Any], today: date) -> tuple[Evidence, ...]:
    lines = entry["evidence"]
    if not 1 <= len(lines) <= MAX_LINES:
        raise RefusedResult(f"an entry has not 1 to {MAX_LINES} evidence lines")
    return tuple(
        Evidence(_date(line["seen"], today), line["address"], line["text"])
        for line in lines
    )


def _details(entry: Mapping[str, Any]) -> dict[Detail, list[str]]:
    details = entry.get("details", {})
    if any(len(lines) > MAX_LINES for lines in details.values()):
        raise RefusedResult(f"a detail section has more than {MAX_LINES} lines")
    return {Detail(heading): lines for heading, lines in details.items()}

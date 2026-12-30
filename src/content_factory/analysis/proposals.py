"""The ideas in the researcher's result: their form and what each may hold."""

import re
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from content_factory.analysis.errors import RefusedResult
from content_factory.production.designs import is_design_id
from content_factory.production.schema import object_schema
from content_factory.trends.model import trend_name

MAX_IDEAS = 10
MAX_TRENDS = 5
MAX_REFERENCES = 5
_TEXT_LENGTH = 600  # of the inspiration and of why now
_BRIEF_LENGTH = 300  # of each part of a design brief and of an address
_NOTE_LENGTH = 200
_ADDRESS = re.compile(r"https?://\S+")

_TEXT = {"type": "string"}
_REFERENCE = object_schema(address=_TEXT, note=_TEXT)
_DESIGN_BRIEF = object_schema(
    look=_TEXT,
    colours=_TEXT,
    lettering=_TEXT,
    motion=_TEXT,
    references={"type": "array", "items": _REFERENCE},
)
# Exactly one of `design` and `design_brief`, which `idea_proposals` checks.
IDEA_SCHEMA = {
    "type": "object",
    "properties": {
        "inspiration": _TEXT,
        "why_now": _TEXT,
        "trends": {"type": "array", "items": _TEXT},
        "design": _TEXT,
        "design_brief": _DESIGN_BRIEF,
    },
    "required": ["inspiration", "why_now", "trends"],
    "additionalProperties": False,
}


@dataclass(frozen=True)
class Reference:
    address: str
    note: str  # what to take from it


@dataclass(frozen=True)
class DesignBrief:
    """A design that does not exist yet."""

    look: str
    colours: str
    lettering: str
    motion: str
    references: tuple[Reference, ...]


@dataclass(frozen=True)
class IdeaProposal:
    """An idea the researcher returned. Every text in it is one line."""

    inspiration: str
    why_now: str
    trends: tuple[str, ...]
    design: str | DesignBrief  # the id of a design, or a brief


def idea_proposals(entries: Sequence[Mapping[str, Any]]) -> tuple[IdeaProposal, ...]:
    """The entries, which have the form of `IDEA_SCHEMA`, as values.

    Raises `RefusedResult`, and `InvalidTrend` for a name no trend can have.
    """
    if len(entries) > MAX_IDEAS:
        raise RefusedResult(f"more than {MAX_IDEAS} ideas")
    return tuple(_proposal(entry) for entry in entries)


def _proposal(entry: Mapping[str, Any]) -> IdeaProposal:
    if ("design" in entry) == ("design_brief" in entry):
        raise RefusedResult("an idea has not exactly one of a design and a brief")
    if not 1 <= len(entry["trends"]) <= MAX_TRENDS:
        raise RefusedResult(f"an idea has not 1 to {MAX_TRENDS} trends")
    design = (
        _design_id(entry["design"])
        if "design" in entry
        else design_brief(entry["design_brief"])
    )
    return IdeaProposal(
        _line(entry["inspiration"], "an inspiration", _TEXT_LENGTH),
        _line(entry["why_now"], "why now", _TEXT_LENGTH),
        tuple(trend_name(name) for name in entry["trends"]),
        design,
    )


def _design_id(value: str) -> str:
    if not is_design_id(value):
        raise RefusedResult("an idea's design is not a design id")
    return value


def design_brief(brief: Mapping[str, Any]) -> DesignBrief:
    """The brief, within its limits. Raises `RefusedResult`."""
    if not 1 <= len(brief["references"]) <= MAX_REFERENCES:
        raise RefusedResult(f"a brief has not 1 to {MAX_REFERENCES} references")
    return DesignBrief(
        _line(brief["look"], "a brief's look", _BRIEF_LENGTH),
        _line(brief["colours"], "a brief's colours", _BRIEF_LENGTH),
        _line(brief["lettering"], "a brief's lettering", _BRIEF_LENGTH),
        _line(brief["motion"], "a brief's motion", _BRIEF_LENGTH),
        tuple(_reference(each) for each in brief["references"]),
    )


def _reference(entry: Mapping[str, Any]) -> Reference:
    address = entry["address"]
    _check(address, "a reference's address", _BRIEF_LENGTH)
    if not _ADDRESS.fullmatch(address):
        raise RefusedResult("a reference's address is not http or https without spaces")
    return Reference(address, _line(entry["note"], "a reference's note", _NOTE_LENGTH))


def _line(value: str, what: str, limit: int) -> str:
    """`value` with every run of whitespace, line breaks included, as one space."""
    line = " ".join(value.split())
    _check(line, what, limit)
    return line


def _check(value: str, what: str, limit: int) -> None:
    if not 1 <= len(value) <= limit:
        raise RefusedResult(f"{what} has not 1 to {limit} characters")
    # Refused here, as the database would refuse the whole result for it.
    if any(unicodedata.category(c) in ("Cc", "Cs") for c in value):
        raise RefusedResult(f"{what} holds a character that is not text")

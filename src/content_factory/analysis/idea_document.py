"""The text of a researcher's idea file (docs/ideas.md)."""

from collections.abc import Sequence

from content_factory.analysis.errors import RefusedResult
from content_factory.analysis.proposals import (
    DesignBrief,
    IdeaProposal,
    design_brief,
)

_BRIEF_HEADING = "Design brief"
_TRENDS_HEADING = "Trends"
_TREND_LABEL = "Trend"
_BRIEF_PARTS = ("Look", "Colours", "Lettering", "Motion")


def idea_document(proposal: IdeaProposal, trends: Sequence[str]) -> str:
    """Every value is one line behind its label, so none can start a line and
    pose as a heading or an entry.
    """
    sections = {
        "Idea": [
            f"Inspiration: {proposal.inspiration}",
            f"Why now: {proposal.why_now}",
        ],
        _TRENDS_HEADING: [f"{_TREND_LABEL}: {name}" for name in trends],
    }
    if isinstance(proposal.design, DesignBrief):
        sections[_BRIEF_HEADING] = _brief(proposal.design)
    else:
        sections["Design"] = [f"Design: {proposal.design}"]
    return "\n".join(
        f"## {heading}\n\n" + "".join(f"- {entry}\n" for entry in entries)
        for heading, entries in sections.items()
    )


def _brief(brief: DesignBrief) -> list[str]:
    return [
        f"Look: {brief.look}",
        f"Colours: {brief.colours}",
        f"Lettering: {brief.lettering}",
        f"Motion: {brief.motion}",
        *(f"Reference: {each.address} ({each.note})" for each in brief.references),
    ]


def read_trends(text: str) -> list[str]:
    """The names of the trends an idea's file lists."""
    return [
        value
        for label, value in _entries(text, _TRENDS_HEADING)
        if label == _TREND_LABEL
    ]


def read_brief(text: str) -> DesignBrief | None:
    """The brief of an idea's file, or None when it has no usable one."""
    parts: dict[str, list[str]] = {}
    references: list[dict[str, str]] = []
    for label, value in _entries(text, _BRIEF_HEADING):
        if label == "Reference":
            address, _, note = value.partition(" (")
            references.append({"address": address, "note": note.removesuffix(")")})
        else:
            parts.setdefault(label, []).append(value)
    if any(len(parts.get(label, ())) != 1 for label in _BRIEF_PARTS):
        return None
    entries = {label.lower(): parts[label][0] for label in _BRIEF_PARTS}
    try:
        return design_brief({**entries, "references": references})
    except RefusedResult:
        return None


def _entries(text: str, heading: str) -> list[tuple[str, str]]:
    """The `- Label: value` lines of one section."""
    entries = []
    inside = False
    for line in text.splitlines():
        if line.startswith("## "):
            inside = line.removeprefix("## ").strip() == heading
        elif inside and line.startswith("- "):
            label, separator, value = line.removeprefix("- ").partition(": ")
            if separator:
                entries.append((label, value))
    return entries

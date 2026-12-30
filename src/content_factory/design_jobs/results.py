"""The form of what the design roles return, and what is made of it."""

import re
from collections.abc import Mapping, Sequence
from typing import Any

from content_factory.design_jobs.unseen import holds_unseen
from content_factory.production.schema import object_schema

HEADINGS = (
    "Look",
    "Colours",
    "Lettering",
    "Motion",
    "Story pattern",
    "Using the kit",
)

_TEXT = {"type": "string"}
_MATCH = object_schema(matches=_TEXT, differs=_TEXT)
SPECIFICATION_SCHEMA = object_schema(design=_TEXT)
KIT_SCHEMA = object_schema(summary=_TEXT)
COMPARISON_SCHEMA = object_schema(
    brief=_MATCH,
    references={
        "type": "array",
        "items": object_schema(
            address=_TEXT, opened={"type": "boolean"}, matches=_TEXT, differs=_TEXT
        ),
    },
)

_HEADING = re.compile(r"##[ \t]+(.+?)[ \t]*")


def specification_problem(result: Mapping[str, Any]) -> str | None:
    """Why the text cannot be a `DESIGN.md`, or None."""
    text = result["design"]
    if not _is_storable(text):
        return "the design holds a character that is not text"
    if holds_unseen(text):
        # The owner approves what they can read, and the kit builder gets it all.
        return "the design holds an invisible or control character"
    filled = set()
    heading = None
    for line in text.splitlines():
        found = _HEADING.fullmatch(line)
        if found:
            heading = found[1]
        elif line.strip() and not line.startswith("#"):
            filled.add(heading)
    lacking = [name for name in HEADINGS if name not in filled]
    if lacking:
        return f"no section with text for: {', '.join(lacking)}"
    return None


def comparison_problem(
    result: Mapping[str, Any], addresses: Sequence[str]
) -> str | None:
    """Why the comparison is not one of the brief and each of its references."""
    found = [each["address"] for each in result["references"]]
    if sorted(found) != sorted(addresses):
        return "the references are not exactly those of the brief, one entry each"
    texts = [result["brief"], *result["references"]]
    if not all(_is_storable(each["matches"] + each["differs"]) for each in texts):
        return "the comparison holds a character that is not text"
    if any(holds_unseen(each["matches"] + each["differs"]) for each in texts):
        return "the comparison holds an invisible or control character"
    return None


def comparison_document(result: Mapping[str, Any]) -> str:
    """`comparison.md`. Every value is one line behind its label."""
    sections = ["# Comparison", "## The brief", _points(result["brief"])]
    for reference in result["references"]:
        sections.append(f"## Reference: {_line(reference['address'])}")
        sections.append(
            _points(reference)
            if reference["opened"]
            else "The reference could not be opened."
        )
    return "\n\n".join(sections) + "\n"


def _points(entry: Mapping[str, Any]) -> str:
    return f"- Matches: {_line(entry['matches'])}\n- Differs: {_line(entry['differs'])}"


def _line(text: str) -> str:
    return " ".join(text.split())


def _is_storable(text: str) -> bool:
    if "\0" in text:
        return False
    try:
        text.encode()
    except UnicodeEncodeError:
        return False
    return True

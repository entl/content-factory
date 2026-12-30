"""The text of a researcher's idea file (docs/ideas.md)."""

from collections.abc import Sequence

from content_factory.analysis.proposals import DesignBrief, IdeaProposal


def idea_document(proposal: IdeaProposal, trends: Sequence[str]) -> str:
    """Every value is one line behind its label, so none can start a line and
    pose as a heading or an entry.
    """
    sections = {
        "Idea": [
            f"Inspiration: {proposal.inspiration}",
            f"Why now: {proposal.why_now}",
        ],
        "Trends": [f"Trend: {name}" for name in trends],
    }
    if isinstance(proposal.design, DesignBrief):
        sections["Design brief"] = _brief(proposal.design)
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

"""How new knowledge changes a trend."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date

from content_factory.trends.model import Detail, Evidence, Stage, Trend


@dataclass(frozen=True)
class TrendUpdate:
    """What changes. A section given replaces the old one; the rest is kept."""

    stage: Stage | None = None
    last_seen: date | None = None
    details: Mapping[Detail, Sequence[str]] = field(default_factory=dict)
    evidence: Sequence[Evidence] = ()


def updated(trend: Trend, update: TrendUpdate) -> Trend:
    """`trend` with the update, under the name it already has."""
    return Trend(
        name=trend.name,
        stage=trend.stage if update.stage is None else update.stage,
        last_seen=trend.last_seen if update.last_seen is None else update.last_seen,
        # Older evidence first, and an exact repeat only once.
        evidence=tuple(dict.fromkeys((*trend.evidence, *update.evidence))),
        details={**trend.details, **update.details},
    )


def returned(archived: Trend, seen_again: Trend) -> Trend:
    """An archived trend that was added again."""
    return updated(
        archived,
        TrendUpdate(
            seen_again.stage,
            seen_again.last_seen,
            seen_again.details,
            seen_again.evidence,
        ),
    )

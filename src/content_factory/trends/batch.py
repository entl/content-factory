"""One trend of a change that is applied as a whole."""

from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from content_factory.trends.document import parse, render
from content_factory.trends.model import Trend


class Place(StrEnum):
    """Where the trend is before the write, and so where it goes."""

    NEW = "new"
    RETURNED = "returned"  # from the archive to the active ones
    UPDATED = "updated"
    ARCHIVED = "archived"  # from the active ones to the archive


@dataclass(frozen=True)
class TrendWrite:
    """The trend as it is to be stored. Writing it again changes nothing more."""

    trend: Trend
    place: Place

    def to_json(self) -> dict[str, Any]:
        return {"place": self.place.value, "trend": render(self.trend)}

    @classmethod
    def from_json(cls, saved: dict[str, Any]) -> "TrendWrite":
        return cls(parse(saved["trend"]), Place(saved["place"]))

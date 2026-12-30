"""Which trends an idea's file names, and how the pages link to a trend."""

from pathlib import PurePosixPath

from content_factory.analysis.idea_document import read_trends
from content_factory.api.views import IdeaTrendView, TrendState
from content_factory.trends.errors import InvalidTrend
from content_factory.trends.identity import file_name, identity
from content_factory.trends.model import TrendListing


def link_id(name: str) -> str:
    """The same for every name of one trend, and usable in an address."""
    return PurePosixPath(file_name(name)).stem


def named_trends(text: str | None) -> dict[str, str]:
    """The trends an idea's file names: the name by the trend's identity."""
    found: dict[str, str] = {}
    for name in () if text is None else read_trends(text):
        # A file edited by hand may name what can be no trend.
        try:
            found.setdefault(identity(name), name)
        except InvalidTrend:
            continue
    return found


class IdeaTrends:
    """The trends of ideas, told from one reading of the trends."""

    def __init__(self, listing: TrendListing) -> None:
        states: list[tuple[TrendState, str, str]] = [
            *(("active", each.identity, each.name) for each in listing.active),
            *(("archived", each.identity, each.name) for each in listing.archived),
        ]
        self._known = {key: (state, name) for state, key, name in states}

    def of(self, text: str | None) -> list[IdeaTrendView]:
        views = []
        for key, written in named_trends(text).items():
            state, name = self._known.get(key, ("not_found", written))
            views.append(IdeaTrendView(link_id(name), name, state))
        return views

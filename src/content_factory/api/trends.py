"""The read of the trends and the ideas made from each."""

from collections import defaultdict
from collections.abc import Callable

from content_factory.api.trend_links import link_id, named_trends
from content_factory.api.views import (
    EvidenceView,
    TrendIdeaView,
    TrendsView,
    TrendView,
    UnreadableTrendView,
)
from content_factory.storage.repositories import OpenStore
from content_factory.trends.model import Trend, TrendListing

# The text of an idea by its path in DATA_DIR, or None when it gives none.
ReadIdea = Callable[[str], str | None]


class TrendViews:
    def __init__(
        self,
        open_store: OpenStore,
        listing: Callable[[], TrendListing],
        read_idea: ReadIdea,
    ) -> None:
        self._open_store = open_store
        self._listing = listing
        self._read_idea = read_idea

    def trends(self) -> TrendsView:
        listing = self._listing()
        ideas = self._ideas_by_trend()

        def view(trend: Trend) -> TrendView:
            return TrendView(
                id=link_id(trend.name),
                name=trend.name,
                stage=trend.stage,
                last_seen=trend.last_seen,
                evidence=[
                    EvidenceView(each.seen, each.address, each.text)
                    for each in trend.evidence
                ],
                ideas=ideas.get(trend.identity, []),
            )

        return TrendsView(
            active=[view(trend) for trend in listing.active],
            archived=[view(trend) for trend in listing.archived],
            unreadable=[
                UnreadableTrendView(each.name, each.archived, each.reason)
                for each in listing.skipped
            ],
        )

    def _ideas_by_trend(self) -> dict[str, list[TrendIdeaView]]:
        """The researcher's ideas, oldest first, by the identity of each trend."""
        with self._open_store() as store:
            ideas = store.ideas.list_all()
            serials = {each.id: each.slug for each in store.serials.list_all()}
        found: defaultdict[str, list[TrendIdeaView]] = defaultdict(list)
        for idea in ideas:
            if idea.origin != "researcher":
                continue
            view = TrendIdeaView(
                idea.slug,
                idea.status,
                None if idea.serial_id is None else serials[idea.serial_id],
            )
            for key in named_trends(self._read_idea(idea.path)):
                found[key].append(view)
        return found

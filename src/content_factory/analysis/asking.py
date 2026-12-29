"""The owner asks for an analysis; the pipeline worker runs it."""

from content_factory.pipeline.ports import Clock
from content_factory.storage.records import Analysis
from content_factory.storage.repositories import OpenStore

REQUESTED = (
    "An analysis was requested. It starts between two steps while the factory "
    "(serve) runs."
)


class AnalysisPending(Exception):
    """An analysis is requested, running or waiting, so no second one starts."""


class AnalysisRequests:
    def __init__(self, open_store: OpenStore, clock: Clock, scheduled: bool) -> None:
        self._open_store = open_store
        self._clock = clock
        self._scheduled = scheduled

    def request(self) -> None:
        """Raises `AnalysisPending` saying which it is."""
        with self._open_store() as store:
            # With the schedule off, a scheduled one that was left is not to run.
            if not self._scheduled:
                store.analyses.discard_scheduled()
            if store.analyses.request("owner", "", self._clock()) is None:
                raise AnalysisPending(_pending(store.analyses.unfinished()))


def _pending(analysis: Analysis | None) -> str:
    # None: it ended between the refusal and the look.
    state = "requested, running or waiting" if analysis is None else analysis.status
    return f"an analysis is already {state}"

"""The read of where the collection and the trend analysis stand."""

from collections.abc import Callable

from content_factory.analysis import rules
from content_factory.api.views import (
    AnalysisState,
    EndedAnalysisView,
    ResearchStatus,
    UnfinishedAnalysisView,
    WorkerState,
)
from content_factory.collection.status import CollectionStatus
from content_factory.pipeline.journal import Journal
from content_factory.pipeline.ports import Clock
from content_factory.storage.records import Analysis
from content_factory.storage.repositories import OpenStore, Store


class ResearchReader:
    def __init__(
        self,
        open_store: OpenStore,
        clock: Clock,
        scheduled: bool,
        worker: Callable[[], WorkerState],
        collection: CollectionStatus,
    ) -> None:
        self._open_store = open_store
        self._journal = Journal(open_store)
        self._clock = clock
        self._scheduled = scheduled
        self._worker = worker
        self._collection = collection

    def status(self) -> ResearchStatus:
        return ResearchStatus(self._analysis(), self._collection.of_sources())

    def _analysis(self) -> AnalysisState:
        now = self._clock()
        plan_wait = self._journal.plan_wait(now)
        with self._open_store() as store:
            unfinished = store.analyses.unfinished()
            last_ended = store.analyses.last_ended()
            latest = store.analyses.latest_ended()
            last = None if latest is None else _ended(store, latest)
        return AnalysisState(
            unfinished=(
                None
                if unfinished is None
                else UnfinishedAnalysisView(
                    status=unfinished.status,
                    origin=unfinished.origin,
                    requested_at=unfinished.requested_at,
                    # A limit hit by anything holds it, unless it runs already.
                    waits_until=None if unfinished.status == "running" else plan_wait,
                )
            ),
            last=last,
            scheduled=self._scheduled,
            next_due=(
                rules.next_due(now, last_ended, plan_wait) if self._scheduled else None
            ),
            worker=self._worker(),
        )


def _ended(store: Store, analysis: Analysis) -> EndedAnalysisView:
    assert analysis.ended_at is not None
    decision = (
        None
        if analysis.decision_id is None
        else store.decisions.get(analysis.decision_id)
    )
    return EndedAnalysisView(
        status=analysis.status,
        ended_at=analysis.ended_at,
        failure_reason=analysis.failure_reason,
        decision_id=analysis.decision_id,
        decision_open=decision is not None and decision.answer is None,
    )

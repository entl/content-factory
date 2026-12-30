"""`step_runs` as the record of what is finished, and the waits for the plan."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from content_factory.pipeline.outcome import Outcome
from content_factory.storage.records import NewStepRun, StepRun
from content_factory.storage.repositories import OpenStore, Store

# What follows from a step and is saved together with it.
Changes = Callable[[Store], None]

PLAN_WAIT_REASON = "the Claude plan is used up"


@dataclass(frozen=True)
class Entry:
    run: StepRun
    fresh: bool  # False: an earlier call already did some or all of the work

    @property
    def saved(self) -> Outcome | None:
        if self.run.finished_at is None:
            return None
        return Outcome.from_json(self.run.result)


class Journal:
    def __init__(self, open_store: OpenStore) -> None:
        self._open_store = open_store

    def begin(self, work: NewStepRun, starting: Changes) -> Entry:
        """The run of this work, step and round; a new one is saved as running."""
        with self._open_store() as store:
            run = store.step_runs.find(work)
            if run is None:
                starting(store)
                return Entry(store.step_runs.start(work), fresh=True)
            if run.status == "waiting":
                run = store.step_runs.resume(run.id)
            return Entry(run, fresh=False)

    def finish(self, run: StepRun, outcome: Outcome, changes: Changes) -> None:
        with self._open_store() as store:
            changes(store)
            store.step_runs.finish(run.id, outcome.status, outcome.to_json())

    def wait(self, run: StepRun, until: datetime) -> None:
        with self._open_store() as store:
            store.step_runs.mark_waiting(run.id, PLAN_WAIT_REASON, until)

    def plan_wait(self, now: datetime) -> datetime | None:
        """When the plan can be used again, or None when it can be now.

        A limit hit by a step, the trend analysis or a design job holds all three.
        """
        with self._open_store() as store:
            waits = (
                store.step_runs.latest_wait(),
                store.analyses.latest_wait(),
                store.design_jobs.latest_wait(),
            )
        return max((each for each in waits if each and each > now), default=None)

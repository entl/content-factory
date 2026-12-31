"""The reads of the design jobs."""

from datetime import datetime
from typing import Literal

from content_factory.api.views import DesignJobView
from content_factory.design_jobs import rules
from content_factory.pipeline.journal import Journal
from content_factory.pipeline.ports import Clock
from content_factory.storage.records import DesignJob
from content_factory.storage.repositories import OpenStore


class DesignJobViews:
    def __init__(self, open_store: OpenStore, clock: Clock) -> None:
        self._open_store = open_store
        self._journal = Journal(open_store)
        self._clock = clock

    def of(self, job: DesignJob) -> DesignJobView:
        return self._views([job])[0]

    def newest_by_idea(self) -> dict[str, DesignJobView]:
        return {
            view.idea_slug: view
            for view in self._views(self._jobs())
            if view.idea_slug is not None
        }

    def newest_by_design(self) -> dict[str, DesignJobView]:
        return {
            view.design_id: view
            for view in self._views(self._jobs())
            if view.design_id is not None
        }

    def every(self) -> list[DesignJobView]:
        """The unfinished ones, oldest first, then the ended ones, newest first."""
        jobs = self._jobs()
        unfinished = [job for job in jobs if rules.is_open(job)]
        ended = [job for job in jobs if not rules.is_open(job)]
        return self._views(unfinished + sorted(ended, key=_when_ended, reverse=True))

    def _jobs(self) -> list[DesignJob]:
        with self._open_store() as store:
            return store.design_jobs.list_all()

    def _views(self, jobs: list[DesignJob]) -> list[DesignJobView]:
        now = self._clock()
        plan_wait = self._journal.plan_wait(now)
        views = []
        for job in jobs:
            waiting_for: Literal["production", "plan", "owner"] | None = None
            if job.status == "asking":
                waiting_for = "owner"
            elif job.status in ("ready", "waiting"):
                # A limit hit by anything holds every job.
                waiting_for = "production" if plan_wait is None else "plan"
            views.append(
                DesignJobView(
                    id=job.id,
                    name=job.name,
                    idea_slug=job.idea_slug,
                    design_id=job.design_id,
                    status=job.status,
                    step=job.step,
                    round=job.set_round,
                    waiting_for=waiting_for,
                    waits_until=plan_wait if waiting_for == "plan" else None,
                    decision_id=job.decision_id,
                )
            )
        return views


def _when_ended(job: DesignJob) -> tuple[datetime, int]:
    assert job.ended_at is not None
    return job.ended_at, job.id

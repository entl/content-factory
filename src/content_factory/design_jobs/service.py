"""The design jobs, run by the pipeline after all other work.

Only the pipeline runs them, under its lock, so a step found as running was cut
off and is run again.
"""

import logging
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path

from content_factory.analysis.proposals import DesignBrief, design_brief
from content_factory.design_jobs import questions, rules
from content_factory.design_jobs.ports import (
    ComparisonRequest,
    DemoStudio,
    DesignShelf,
    DesignTeam,
    KitRequest,
    SpecificationRequest,
    UnusableKit,
    Workshop,
)
from content_factory.errors import StorageError, UnstorableValue
from content_factory.pipeline.journal import Journal
from content_factory.pipeline.outcome import storable
from content_factory.pipeline.ports import Clock, Progressed
from content_factory.production.ports import PlanReached, StepFailed
from content_factory.storage.records import (
    DesignJob,
    DesignQuestion,
    DesignStep,
    NewDecision,
)
from content_factory.storage.repositories import OpenStore, Store

_log = logging.getLogger(__name__)


class DesignLine:
    def __init__(
        self,
        *,
        open_store: OpenStore,
        team: DesignTeam,
        studio: DemoStudio,
        workshop: Workshop,
        shelf: DesignShelf,
        clock: Clock,
        max_rounds: int,
        plan_wait: timedelta,
    ) -> None:
        """`plan_wait` is how long to wait when the plan names no reset time."""
        self._open_store = open_store
        self._journal = Journal(open_store)
        self._team = team
        self._studio = studio
        self._workshop = workshop
        self._shelf = shelf
        self._clock = clock
        self._max_rounds = max_rounds
        self._plan_wait = plan_wait
        self._steps: dict[DesignStep, Callable[[DesignJob], None]] = {
            "specification": self._specify,
            "review": self._ask_text_approval,
            "kit": self._build,
            "demo": self._film,
            "comparison": self._compare,
            "approval": self._ask_approval,
            "publishing": self._publish,
        }

    def apply_answers(self) -> None:
        """Act on the answers, and publish what was approved: no role is needed.

        Raises `StorageError`; nothing else, so that production goes on.
        """
        for job in self._jobs():
            if job.status == "asking":
                self._guarded(job, self._apply_answer)
        for job in self._jobs():
            if job.step == "publishing" and job.status in ("ready", "running"):
                self._run(job)

    def run_step(self) -> Progressed:
        """One step of the oldest job that can go on."""
        job = next(
            (
                each
                for each in self._jobs()
                if rules.is_open(each)
                and each.status != "asking"
                and each.step != "publishing"
            ),
            None,
        )
        if job is None:
            return Progressed(worked=False)
        wait = self._journal.plan_wait(self._clock())
        if wait is not None:
            return Progressed(worked=False, resume=wait)
        return Progressed(worked=self._run(job))

    def _jobs(self) -> list[DesignJob]:
        with self._open_store() as store:
            return store.design_jobs.list_all()

    def _save(self, job: DesignJob) -> None:
        with self._open_store() as store:
            store.design_jobs.save(job)

    def _run(self, job: DesignJob) -> bool:
        return self._guarded(job, self._run_step)

    def _guarded(self, job: DesignJob, action: Callable[[DesignJob], None]) -> bool:
        """Whether the action got as far as saving the job's new state."""
        try:
            action(job)
        except StorageError:
            raise
        except Exception as error:  # noqa: BLE001 - production must go on
            _log.error("design job %d failed: %s", job.id, type(error).__name__)
            return False
        return True

    def _run_step(self, job: DesignJob) -> None:
        job = rules.started(job)
        self._save(job)
        try:
            self._steps[job.step](job)
        except PlanReached as limit:
            self._wait(job, limit.resets_at)
        except StepFailed as error:
            self._escalate(job, str(error))
        # A result the database refuses would have the role run again and again.
        except UnstorableValue:
            self._escalate(job, "its result could not be stored in the database")
        except StorageError:
            raise
        except Exception as error:  # noqa: BLE001 - every failure escalates
            _log.warning("design job %d: %s", job.id, type(error).__name__)
            self._escalate(job, questions.unexpected(error))

    def _wait(self, job: DesignJob, resets_at: datetime | None) -> None:
        now = self._clock()
        if resets_at is None or resets_at <= now:
            resets_at = now + self._plan_wait
        self._save(rules.waiting(job, resets_at))

    def _escalate(self, job: DesignJob, reason: str) -> None:
        with self._open_store() as store:
            _ask(store, job, "failure", questions.failure(job, storable(reason)))

    def _specify(self, job: DesignJob) -> None:
        request = SpecificationRequest(
            _brief_of(job),
            job.specification,
            job.comparison,
            job.instructions,
            self._pictures_of(job),
        )
        # Not written into the job's folder, where the kit builder works.
        specification = self._team.specify(request)
        self._save(rules.specified(job, specification))

    def _build(self, job: DesignJob) -> None:
        self._workshop.write_design(job.id, job.approved_specification)
        self._team.build_kit(
            KitRequest(
                self._workshop.folder(job.id),
                _brief_of(job),
                job.comparison,
                job.instructions,
                job.feedback,
            )
        )
        self._save(rules.built(job))

    def _film(self, job: DesignJob) -> None:
        try:
            self._studio.film(job.id, self._workshop.checked_kit(job.id))
        except UnusableKit as error:
            # It may hold the end of a render's log, which can hold anything.
            reason = storable(str(error))
            if rules.has_fix_round(job):
                self._save(rules.rejected_kit(job, reason))
            else:
                # The question is about the kit step, which gets the reason again.
                self._escalate(replace(job, step="kit", feedback=reason), reason)
        else:
            self._save(rules.filmed(job))

    def _compare(self, job: DesignJob) -> None:
        comparison = self._team.compare(
            ComparisonRequest(
                _brief_of(job),
                job.specification,
                self._workshop.stills(job.id),
                job.instructions,
                self._pictures_of(job),
            )
        )
        self._save(rules.compared(job, comparison))

    def _ask_text_approval(self, job: DesignJob) -> None:
        material = self._workshop.show_text(job.id, job.round, job.specification)
        question = questions.text_approval(job, self._max_rounds, material)
        with self._open_store() as store:
            _ask(store, job, "approval", question)

    def _ask_approval(self, job: DesignJob) -> None:
        material = self._workshop.show(
            job.id, job.round, job.specification, job.comparison
        )
        question = questions.approval(job, self._max_rounds, material)
        with self._open_store() as store:
            _ask(store, job, "approval", question)

    def _pictures_of(self, job: DesignJob) -> tuple[Path, ...]:
        """The reference pictures of the library design the job builds."""
        if job.design_id is None:
            return ()
        return self._shelf.reference_pictures(job.design_id)

    def _publish(self, job: DesignJob) -> None:
        # A design of the library keeps its id; a taken name fails the move.
        if not self._workshop.is_published(job.id, job.name):
            if job.design_id is None:
                job = self._renamed(job)
            # Before the move: a restart must know where to look for it.
            self._save(job)
            self._workshop.publish(job.id, job.name, job.specification)
        try:
            self._shelf.add_published(
                job.name,
                _brief_of(job).look,
                self._workshop.shown_stills(job.id, job.round),
            )
            self._workshop.clear(job.id)
        except OSError as error:
            # The design is published, so there is nothing to ask: the next pass
            # does the rest.
            _log.warning("design job %d is finished later: %s", job.id, error.strerror)
            return
        self._save(rules.published(job, self._clock()))

    def _renamed(self, job: DesignJob) -> DesignJob:
        """With a name that nothing took since the job started."""
        others = [
            each.name
            for each in self._jobs()
            if each.id != job.id and each.status != "rejected"
        ]
        with self._open_store() as store:
            others += [each.design_id for each in store.design_library.list_all()]
        return replace(job, name=self._workshop.free_name(job.name, others))

    def _apply_answer(self, job: DesignJob) -> None:
        assert job.decision_id is not None
        with self._open_store() as store:
            decision = store.decisions.get(job.decision_id)
        assert decision is not None
        if decision.answer is None:
            return
        answered = rules.answered(
            job,
            decision.answer,
            (decision.instructions or "").strip(),
            self._max_rounds,
        )
        job = answered.job
        if job.status == "rejected":
            # Before it counts as ended: a deletion that failed is tried again.
            self._workshop.clear(job.id)
            job = replace(job, ended_at=self._clock())
        with self._open_store() as store:
            if answered.ask_rounds:
                locate = (
                    self._workshop.text_material
                    if job.step == "review"
                    else self._workshop.material
                )
                material = locate(job.id, job.round)
                _ask(store, job, "rounds", questions.rounds_used(job, material))
            else:
                store.design_jobs.save(job)
                if job.status == "rejected" and job.design_id is not None:
                    _archive(store, job.design_id)


def _archive(store: Store, design_id: str) -> None:
    """A rejected proposal is archived; it can be restored and built again."""
    entry = store.design_library.get(design_id)
    if entry is not None:
        store.design_library.save(replace(entry, status="archived"))


def _ask(
    store: Store,
    job: DesignJob,
    question: DesignQuestion,
    decision: NewDecision,
) -> None:
    """The decision and the job's link to it, in the store's one transaction."""
    opened = store.decisions.open(decision)
    store.design_jobs.save(rules.asking(job, question, opened.id))


def _brief_of(job: DesignJob) -> DesignBrief:
    return design_brief(job.brief, min_references=0)

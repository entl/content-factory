"""Runs one round of a step so that a saved result is never made again."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import partial
from pathlib import Path

from content_factory.errors import StorageError, VoiceError
from content_factory.pipeline import design_wait
from content_factory.pipeline.design_wait import DesignWait
from content_factory.pipeline.idea_designs import IdeaDesigns
from content_factory.pipeline.journal import Entry, Journal
from content_factory.pipeline.outcome import Outcome, Verdict
from content_factory.pipeline.ports import Clock, RequiredDesign
from content_factory.pipeline.position import Position
from content_factory.pipeline.rules import Finished
from content_factory.pipeline.steps import Job, StepHandler
from content_factory.production.ports import PlanReached, StepFailed
from content_factory.serials import Serials
from content_factory.storage.records import (
    Episode,
    Idea,
    NewStepRun,
    Serial,
    Step,
)
from content_factory.storage.repositories import OpenStore, Store

_VISION_STAGE: frozenset[Step] = frozenset({"safety_check", "vision"})


@dataclass(frozen=True)
class Work:
    """What the step run is about, as stored before the step starts."""

    idea: Idea
    serial: Serial | None
    episode: Episode | None
    design: RequiredDesign | None = None  # what a vision has to be written for

    def step_run(self, step: Step, round: int) -> NewStepRun:
        return NewStepRun(
            step=step,
            round=round,
            idea_id=self.idea.id,
            serial_id=None if self.serial is None else self.serial.id,
            episode_id=None if self.episode is None else self.episode.id,
        )

    def start(self, store: Store) -> None:
        if self.episode is not None and self.episode.status == "pending":
            store.episodes.change_status(self.episode.id, "production")


class StepExecutor:
    def __init__(
        self,
        *,
        data_dir: Path,
        open_store: OpenStore,
        serials: Serials,
        journal: Journal,
        handlers: Mapping[Step, StepHandler],
        clock: Clock,
        plan_wait: timedelta,
        design_wait: DesignWait,
        idea_designs: IdeaDesigns,
    ) -> None:
        self._data_dir = data_dir
        self._open_store = open_store
        self._serials = serials
        self._journal = journal
        self._handlers = handlers
        self._clock = clock
        self._plan_wait = plan_wait
        self._design_wait = design_wait
        self._idea_designs = idea_designs

    def execute(self, step: Step, position: Position) -> Finished | None:
        """The finished run of the position's round, or None while it waits.

        A `StorageError` is raised: the step is then left to be resumed.
        """
        work = self._work(step, position)
        entry = self._journal.begin(
            work.step_run(step, position.round_of(step)), work.start
        )
        if entry.saved is not None:
            return Finished(entry.run.id, entry.saved)
        handler = self._handlers[step]
        job = self._job(position, work, entry)
        try:
            outcome = handler.work(job)
        except PlanReached as limit:
            self._journal.wait(entry.run, self._wait_end(limit.resets_at))
            return None
        except StorageError:
            raise
        except (StepFailed, VoiceError) as error:
            outcome = Outcome(Verdict.FAILED, str(error))
        except Exception as error:  # noqa: BLE001 - every failure escalates
            # Only the type: the message of an unexpected error may hold a secret.
            outcome = Outcome(Verdict.FAILED, type(error).__name__)
        self._journal.finish(
            entry.run, outcome, partial(handler.record, job=job, outcome=outcome)
        )
        return Finished(entry.run.id, outcome)

    def _wait_end(self, resets_at: datetime | None) -> datetime:
        now = self._clock()
        if resets_at is not None and resets_at > now:
            return resets_at
        return now + self._plan_wait

    def _work(self, step: Step, position: Position) -> Work:
        with self._open_store() as store:
            idea = store.ideas.get(position.idea_id)
            assert idea is not None
            serial = store.serials.get_by_id(idea.serial_id) if idea.serial_id else None
            episode = None
            if serial is not None and step not in _VISION_STAGE:
                episode = store.episodes.get(serial.id, position.episode)
        if step != "vision":
            return Work(idea, serial, episode)
        serial = serial or self._start_serial(idea)
        return Work(idea, serial, episode, self._design_wait.required_design(serial.id))

    def _start_serial(self, idea: Idea) -> Serial:
        design = self._idea_designs.proposed(idea)
        proposed = None if design is None else design.design_id

        def link(store: Store, serial: Serial) -> None:
            store.ideas.link_serial(idea.id, serial.id)
            design_wait.tie(store, idea, serial, proposed)

        return self._serials.start(idea.slug, also=link)

    def _job(self, position: Position, work: Work, entry: Entry) -> Job:
        return Job(
            data_dir=self._data_dir,
            idea=work.idea,
            serial=work.serial,
            episode=work.episode,
            feedback=position.feedback,
            take=position.take,
            rebuy=position.rebuy,
            send_again=position.send_again,
            run_id=entry.run.id,
            fresh=entry.fresh,
            design=work.design,
        )

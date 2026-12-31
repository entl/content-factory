"""The pipeline's two operations: submit an idea and run the available work."""

from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, contextmanager
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path

from langgraph.checkpoint.base import BaseCheckpointSaver
from langsmith.run_helpers import tracing_context

from content_factory.decisions import DecisionService
from content_factory.design_jobs.asking import LibraryBuilds
from content_factory.design_library.library import DesignLibrary
from content_factory.design_library.picture_folder import DiskPictureFiles
from content_factory.locking import Locked, file_lock
from content_factory.pipeline import graph
from content_factory.pipeline.bible import Bibles
from content_factory.pipeline.design_wait import DesignWait
from content_factory.pipeline.desk import Desk
from content_factory.pipeline.executor import StepExecutor
from content_factory.pipeline.idea_designs import IdeaDesigns
from content_factory.pipeline.idea_files import IdeaFiles
from content_factory.pipeline.intake import IdeaIntake
from content_factory.pipeline.journal import Journal
from content_factory.pipeline.ports import (
    BetweenSteps,
    Clock,
    Filming,
    IdeaInbox,
    LowPriorityWork,
    Roles,
    Services,
)
from content_factory.pipeline.publishing_calendar import PublishingCalendar
from content_factory.pipeline.publishing_gate import PublishingGate
from content_factory.pipeline.scheduler import Scheduler
from content_factory.pipeline.steps import step_handlers
from content_factory.production.designs import DesignFolders
from content_factory.production.exclusive import ExclusiveRenderer
from content_factory.serials import Serials
from content_factory.storage.repositories import OpenStore

LOCK_FILE = "pipeline.lock"
PLAN_WAIT = timedelta(minutes=30)

OpenSaver = Callable[[], AbstractContextManager[BaseCheckpointSaver[str]]]


class PipelineBusy(Exception):
    """Another process runs the pipeline for this data folder."""


class Pipeline:
    def __init__(
        self,
        *,
        data_dir: Path,
        open_store: OpenStore,
        open_saver: OpenSaver,
        decisions: DecisionService,
        roles: Roles,
        services: Services,
        inbox: IdeaInbox,
        clock: Clock,
        calendar: PublishingCalendar,
        between_steps: BetweenSteps,
        last_in_line: LowPriorityWork,
        plan_wait: timedelta = PLAN_WAIT,
    ) -> None:
        """`plan_wait` is how long to wait when the plan names no reset time."""
        self._data_dir = data_dir
        self._open_store = open_store
        self._between_steps = between_steps
        self._last_in_line = last_in_line
        self._open_saver = open_saver
        self._intake = IdeaIntake(open_store, inbox)
        self._clock = clock
        self._serials = Serials(open_store)
        self._journal = Journal(open_store)
        bibles = Bibles(data_dir)
        library = DesignLibrary(
            open_store, DesignFolders(data_dir), DiskPictureFiles(data_dir)
        )
        self._idea_designs = IdeaDesigns(IdeaFiles(data_dir).read, library)
        self._design_wait = DesignWait(
            open_store, bibles, library, LibraryBuilds(open_store, library, clock)
        )
        self._desk = Desk(open_store, decisions, bibles, clock, self._design_wait)
        self._gate = PublishingGate(open_store, self._serials, calendar)
        self._executor = StepExecutor(
            data_dir=data_dir,
            open_store=open_store,
            serials=self._serials,
            journal=self._journal,
            handlers=step_handlers(roles, _one_render_at_a_time(services), clock),
            clock=clock,
            plan_wait=plan_wait,
            design_wait=self._design_wait,
            idea_designs=self._idea_designs,
        )

    def submit(self, slug: str, text: str) -> None:
        """Put an idea in the inbox; submitting it again changes nothing.

        Raises `IdeaConflict` when another idea has the slug.
        """
        self._intake.submit(slug, text)

    def run(self) -> datetime | None:
        """Take in new idea files, then run work until nothing can proceed.

        Never sleeps.

        Returns the earliest time at which waiting work can resume, or None.
        Raises `PipelineBusy`, and `StorageError`, which leaves the step that was
        running to be resumed.
        """
        # Tracing would send the content to a service outside this PC.
        with (
            self._only_one(),
            tracing_context(enabled=False),
            self._open_saver() as saver,
        ):
            self._intake.pick_up()
            advances = graph.nodes(self._executor, self._desk, self._design_wait)
            return Scheduler(
                saved=graph.Threads(graph.build(advances, saver)),
                open_store=self._open_store,
                serials=self._serials,
                journal=self._journal,
                desk=self._desk,
                design_wait=self._design_wait,
                idea_designs=self._idea_designs,
                clock=self._clock,
                gate=self._gate,
                between_steps=self._between_steps,
                last_in_line=self._last_in_line,
                take_in=self._intake.pick_up,
            ).run()

    @contextmanager
    def _only_one(self) -> Iterator[None]:
        self._data_dir.mkdir(parents=True, exist_ok=True)
        try:
            with file_lock(self._data_dir / LOCK_FILE):
                yield
        except Locked:
            raise PipelineBusy(
                f"another process is running the pipeline for {self._data_dir}"
            ) from None


def _one_render_at_a_time(services: Services) -> Services:
    def queued(filming: Filming) -> Filming:
        return replace(filming, renderer=ExclusiveRenderer(filming.renderer))

    return replace(
        services, silent=queued(services.silent), final=queued(services.final)
    )

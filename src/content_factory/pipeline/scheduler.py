"""Chooses the next node to run, one at a time, until nothing can proceed."""

from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import datetime

from content_factory.pipeline.choice import Candidate, Level, choose
from content_factory.pipeline.design_wait import DesignWait
from content_factory.pipeline.desk import Desk
from content_factory.pipeline.executor import Work
from content_factory.pipeline.graph import Threads
from content_factory.pipeline.idea_designs import IdeaDesigns
from content_factory.pipeline.journal import Journal
from content_factory.pipeline.ports import BetweenSteps, Clock, LowPriorityWork
from content_factory.pipeline.position import Node, Position
from content_factory.pipeline.publishing_calendar import Slot
from content_factory.pipeline.publishing_gate import PublishingGate
from content_factory.serials import Serials
from content_factory.storage.records import Idea, Serial
from content_factory.storage.repositories import OpenStore

_VISION_STAGE = (Node.SAFETY_CHECK, Node.VISION)


@dataclass(frozen=True)
class _Thread:
    """One idea's place in the graph."""

    idea: Idea
    serial: Serial | None
    position: Position


class Scheduler:
    def __init__(
        self,
        *,
        saved: Threads,
        open_store: OpenStore,
        serials: Serials,
        journal: Journal,
        desk: Desk,
        design_wait: DesignWait,
        idea_designs: IdeaDesigns,
        clock: Clock,
        gate: PublishingGate,
        between_steps: BetweenSteps,
        last_in_line: LowPriorityWork,
        take_in: Callable[[], object],
    ) -> None:
        """`take_in` picks up the ideas that arrived while a long step ran."""
        self._saved = saved
        self._open_store = open_store
        self._serials = serials
        self._journal = journal
        self._desk = desk
        self._design_wait = design_wait
        self._idea_designs = idea_designs
        self._clock = clock
        self._gate = gate
        self._between_steps = between_steps
        self._last_in_line = last_in_line
        self._take_in = take_in

    def run(self) -> datetime | None:
        """Return when waiting work can resume, or None. Never sleeps."""
        while True:
            # First, as it takes long: what is read below is then current.
            resume = self._between_steps.run_due()
            self._last_in_line.apply_answers()
            threads = list(self._threads())
            due = next((each for each in threads if self._is_paperwork(each)), None)
            if due is not None:
                self._saved.advance(due.position)
                continue
            now = self._clock()
            plan_wait = self._journal.plan_wait(now)
            ready: dict[int, tuple[_Thread, Candidate]] = {}
            waits: list[datetime] = [] if resume is None else [resume]
            for thread in threads:
                candidate = self._candidate(thread)
                if candidate is None:
                    continue
                # Publishing uses no role: it goes on during a plan wait, and
                # only the calendar holds it.
                if thread.position.next is Node.PUBLISHING:
                    slot = self._publishing_slot(thread, now)
                    if slot.at is not None:
                        waits.append(slot.at)
                    if not slot.now:
                        continue
                elif plan_wait is not None:
                    waits.append(plan_wait)
                    continue
                ready[thread.idea.id] = (thread, candidate)
            chosen = choose([candidate for _, candidate in ready.values()])
            if chosen is None:
                progressed = self._last_in_line.run_step()
                if progressed.worked:
                    self._take_in()
                    continue
                if progressed.resume is not None:
                    waits.append(progressed.resume)
                return min(waits, default=None)
            self._saved.advance(ready[chosen.idea_id][0].position)

    def _publishing_slot(self, thread: _Thread, now: datetime) -> Slot:
        assert thread.serial is not None
        with self._open_store() as store:
            episode = store.episodes.get(thread.serial.id, thread.position.episode)
        assert episode is not None
        work = Work(thread.idea, thread.serial, episode)
        run = work.step_run("publishing", thread.position.round_of("publishing"))
        return self._gate.slot(run, now)

    def _threads(self) -> Iterator[_Thread]:
        """Every idea that can still get work, oldest first."""
        with self._open_store() as store:
            ideas = store.ideas.list_all()
            serials = {serial.id: serial for serial in store.serials.list_all()}
        for idea in ideas:
            serial = None if idea.serial_id is None else serials[idea.serial_id]
            if idea.status == "dropped":
                continue
            if serial is not None and serial.status in ("finished", "dropped"):
                continue
            position = self._saved.position(idea.id) or Position(idea.id)
            if position.next is not Node.END:
                yield _Thread(idea, serial, position)

    def _is_paperwork(self, thread: _Thread) -> bool:
        """Asking, acting on an answer or on the end of a wait for a design: no
        role works, so it is done at once.
        """
        if thread.position.next is Node.ASK:
            return True
        if thread.position.next is Node.DESIGN:
            return self._design_wait.is_due(thread.position)
        return (
            thread.position.next is Node.ANSWER
            and self._desk.answered(thread.position) is not None
        )

    def _candidate(self, thread: _Thread) -> Candidate | None:
        """The thread's next step, unless the owner, a design or the serial limit
        holds it.
        """
        position, serial = thread.position, thread.serial
        if position.next in (Node.ANSWER, Node.DESIGN):
            return None
        if position.next in _VISION_STAGE:
            if serial is None and (
                not self._serials.may_start()
                or self._idea_designs.awaiting_image(thread.idea) is not None
            ):
                return None
            return Candidate(
                thread.idea.id,
                Level.NEW_VISION,
                thread.idea.id,
                from_researcher=thread.idea.origin == "researcher",
            )
        assert serial is not None
        paused = self._serials.paused_episodes(serial.id)
        if any(episode.number == position.episode for episode in paused):
            return None
        with self._open_store() as store:
            episode = store.episodes.get(serial.id, position.episode)
        assert episode is not None
        if episode.status == "dropped":
            return None
        level = (
            Level.NEXT_EPISODE
            if episode.status == "pending"
            else Level.EPISODE_IN_PROGRESS
        )
        return Candidate(thread.idea.id, level, serial.id)

"""Chooses the next node to run, one at a time, until nothing can proceed."""

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime
from typing import cast

from langchain_core.runnables import RunnableConfig

from content_factory.pipeline.choice import Candidate, Level, choose
from content_factory.pipeline.desk import Desk
from content_factory.pipeline.graph import Graph, PipelineState
from content_factory.pipeline.journal import Journal
from content_factory.pipeline.ports import Clock
from content_factory.pipeline.position import Node, Position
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
    started: bool  # False: the graph has saved nothing yet


class Scheduler:
    def __init__(
        self,
        *,
        graph: Graph,
        open_store: OpenStore,
        serials: Serials,
        journal: Journal,
        desk: Desk,
        clock: Clock,
    ) -> None:
        self._graph = graph
        self._open_store = open_store
        self._serials = serials
        self._journal = journal
        self._desk = desk
        self._clock = clock

    def run(self) -> datetime | None:
        """Return when waiting work can resume, or None. Never sleeps."""
        while True:
            threads = list(self._threads())
            due = next((each for each in threads if self._is_paperwork(each)), None)
            if due is not None:
                self._advance(due)
                continue
            plan_wait = self._journal.plan_wait(self._clock())
            eligible = {
                each.idea.id: (each, candidate)
                for each in threads
                if (candidate := self._candidate(each)) is not None
            }
            chosen = choose(
                [
                    candidate
                    for thread, candidate in eligible.values()
                    # Publishing uses no role, so it goes on during a plan wait.
                    if plan_wait is None or thread.position.next is Node.PUBLISHING
                ]
            )
            if chosen is None:
                return plan_wait if eligible else None
            self._advance(eligible[chosen.idea_id][0])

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
            saved = self._graph.get_state(_config(idea.id)).values
            position = Position.from_state(saved) if saved else Position(idea.id)
            if position.next is not Node.END:
                yield _Thread(idea, serial, position, bool(saved))

    def _is_paperwork(self, thread: _Thread) -> bool:
        """Asking, or acting on an answer: no role works, so it is done at once."""
        if thread.position.next is Node.ASK:
            return True
        return (
            thread.position.next is Node.ANSWER
            and self._desk.answered(thread.position) is not None
        )

    def _candidate(self, thread: _Thread) -> Candidate | None:
        """The thread's next step, unless the owner or the serial limit holds it."""
        position, serial = thread.position, thread.serial
        if position.next is Node.ANSWER:
            return None
        if position.next in _VISION_STAGE:
            if serial is None and not self._serials.may_start():
                return None
            return Candidate(thread.idea.id, Level.NEW_VISION, thread.idea.id)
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

    def _advance(self, thread: _Thread) -> None:
        """Run one node and save the position it leads to."""
        state = cast(PipelineState, thread.position.to_state())
        self._graph.invoke(
            None if thread.started else state,
            _config(thread.idea.id),
            interrupt_after="*",
            durability="sync",
        )


def _config(idea_id: int) -> RunnableConfig:
    return {"configurable": {"thread_id": f"idea-{idea_id}"}}

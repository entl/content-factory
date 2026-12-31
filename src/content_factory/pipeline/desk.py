"""Asks the owner and acts on the answer."""

from dataclasses import replace
from datetime import datetime
from pathlib import Path

from content_factory.decisions import DecisionService
from content_factory.pipeline import answers, progress
from content_factory.pipeline.answers import Effect
from content_factory.pipeline.design_wait import DesignWait
from content_factory.pipeline.ports import BibleKeeper, Clock, UnusableVision
from content_factory.pipeline.position import Node, Position, Question
from content_factory.production.episode import EpisodePaths
from content_factory.storage.records import Decision, Idea, NewDecision, Serial
from content_factory.storage.repositories import OpenStore, Store

# Paths built on it are relative to DATA_DIR.
_RELATIVE = Path()


class Desk:
    def __init__(
        self,
        open_store: OpenStore,
        decisions: DecisionService,
        bibles: BibleKeeper,
        clock: Clock,
        design_wait: DesignWait,
    ) -> None:
        self._clock = clock
        self._open_store = open_store
        self._decisions = decisions
        self._bibles = bibles
        self._design_wait = design_wait

    def ask(self, position: Position) -> Position:
        """Open the question's decision; asking again opens no second one."""
        asking = position.asking
        assert asking is not None
        with self._open_store() as store:
            idea, serial = _idea_and_serial(store, position)
            episode = None
            if serial is not None and position.episode:
                episode = store.episodes.get(serial.id, position.episode)
        subject = idea.slug
        if episode is not None:
            subject += f" episode {episode.number}"
        self._decisions.open(
            NewDecision(
                kind="approval" if asking.question is Question.VISION else "escalation",
                subject=f"{subject}: {asking.step.replace('_', ' ')}",
                reason=answers.explain(position, self._note(serial, asking.question)),
                material=_material(idea, position),
                serial_id=None if serial is None else serial.id,
                episode_id=None if episode is None else episode.id,
                step_run_id=asking.step_run_id,
            )
        )
        return replace(position, next=Node.ANSWER)

    def _note(self, serial: Serial | None, question: Question) -> str:
        if question is not Question.VISION or serial is None:
            return ""
        return self._design_wait.vision_note(serial)

    def answered(self, position: Position) -> Decision | None:
        """The answered decision of the position's question, or None while open."""
        assert position.asking is not None
        with self._open_store() as store:
            decision = store.decisions.get_for_step_run(position.asking.step_run_id)
        assert decision is not None
        return None if decision.answer is None else decision

    def act(self, position: Position) -> Position:
        decision = self.answered(position)
        assert decision is not None and decision.answer is not None
        answered = answers.apply(
            position, decision.answer, (decision.instructions or "").strip()
        )
        with self._open_store() as store:
            idea, serial = _idea_and_serial(store, position)
            if _dropped(store, idea, serial, position):
                return replace(position, next=Node.END, asking=None)
            # Once production has started, the approval was carried out before.
            starting = answered.effect is Effect.START_PRODUCTION
            if starting and serial is not None and serial.status == "vision":
                if decision.choice not in (None, serial.design_id):
                    return self._rewrite_for(position, serial, decision.choice)
                try:
                    held = self._design_wait.hold(position, serial)
                    if held is not None:
                        return held
                    self._keep_bible(serial, position.episodes)
                except UnusableVision as problem:
                    again = answers.apply(position, "request_changes", str(problem))
                    return again.position
            _carry_out(store, idea, serial, position, answered, self._clock())
        return answered.position

    def _rewrite_for(
        self, position: Position, serial: Serial, design_id: str
    ) -> Position:
        """The owner approved with another design: the vision is written again."""
        self._design_wait.choose(serial, design_id)
        return answers.apply(
            position,
            "request_changes",
            f"Rewrite the vision for the design {design_id} only. Change what that "
            "design touches and keep everything else.",
        ).position

    def _keep_bible(self, serial: Serial, episodes: int) -> None:
        assert serial.design_id is not None
        self._bibles.keep(serial.slug, episodes, serial.design_id, serial.design_id)


def _idea_and_serial(store: Store, position: Position) -> tuple[Idea, Serial | None]:
    idea = store.ideas.get(position.idea_id)
    assert idea is not None
    serial = store.serials.get_by_id(idea.serial_id) if idea.serial_id else None
    return idea, serial


def _dropped(
    store: Store, idea: Idea, serial: Serial | None, position: Position
) -> bool:
    if idea.status == "dropped" or (serial and serial.status == "dropped"):
        return True
    if serial is None or not position.episode:
        return False
    episode = store.episodes.get(serial.id, position.episode)
    return episode is not None and episode.status == "dropped"


def _carry_out(
    store: Store,
    idea: Idea,
    serial: Serial | None,
    position: Position,
    answered: answers.Answered,
    now: datetime,
) -> None:
    """Every effect may be carried out again after a crash."""
    effect = answered.effect
    if effect is Effect.DROP and serial is None:
        store.ideas.change_status(idea.id, "dropped")
    if serial is None:
        return
    if effect is Effect.DROP:
        progress.drop_from(store, serial, position.episode)
    elif effect is Effect.START_PRODUCTION:
        progress.start_production(store, serial, position.episodes)
    elif effect in (Effect.APPROVE_EPISODE, Effect.RECORD_DRAFT):
        episode = store.episodes.get(serial.id, position.episode)
        assert episode is not None
        if effect is Effect.RECORD_DRAFT:
            progress.record_draft(store, serial, episode.id, None, now)
        # Replayed, it must not move the time of the approval.
        elif episode.status not in ("approved", "draft_sent"):
            store.episodes.change_status(episode.id, "approved", now)


def _material(idea: Idea, position: Position) -> str | None:
    """What the owner looks at, relative to DATA_DIR."""
    assert position.asking is not None
    question = position.asking.question
    paths = EpisodePaths(
        data_dir=_RELATIVE, slug=idea.slug, episode_id=f"ep-{position.episode or 1:02d}"
    )
    if question is Question.VISION:
        return paths.vision.as_posix()
    if question is Question.SCRIPT:
        return paths.script.as_posix()
    if question in (Question.VIDEO, Question.DRAFT):
        return paths.video.as_posix()
    if question is Question.SAFETY:
        return idea.path
    return None

"""A serial and the design job of its idea (docs/design-job.md).

The serial is tied to the job when it starts. Its director writes for that design
only, and an approved vision holds production until the job ends. All of it is
kept in the tie, so that a restart loses nothing and acting twice changes nothing.
"""

import json
from dataclasses import dataclass, replace
from pathlib import Path

from content_factory.design_jobs.rules import has_ended
from content_factory.pipeline import progress
from content_factory.pipeline.ports import (
    ApprovedDesign,
    BibleKeeper,
    DesignInTheMaking,
    RequiredDesign,
    UnusableVision,
)
from content_factory.pipeline.position import Node, Position
from content_factory.production.episode import EpisodePaths
from content_factory.storage.records import (
    Decision,
    DesignJob,
    DesignTie,
    Idea,
    NewDecision,
    NewDesignTie,
    Serial,
)
from content_factory.storage.repositories import OpenStore, Store


def tie(store: Store, idea: Idea, serial: Serial) -> None:
    """Tie a serial that starts to its idea's job, unless that was rejected."""
    job = store.design_jobs.latest(idea.slug)
    if job is not None and job.status != "rejected":
        store.design_ties.add(NewDesignTie(serial_id=serial.id, design_job_id=job.id))


def required_design(store: Store, serial_id: int) -> RequiredDesign | None:
    """What the serial's vision has to be written for, or None for a free choice."""
    tied = store.design_ties.get(serial_id)
    if tied is None or tied.state == "ended":
        return None
    job = _job(store, tied)
    if job.status == "approved":
        return ApprovedDesign(job.name)
    return DesignInTheMaking(job.name, json.dumps(job.brief, ensure_ascii=False))


@dataclass(frozen=True)
class _Held:
    """A serial at the design node, as stored."""

    serial: Serial
    tie: DesignTie
    job: DesignJob
    answered: Decision | None  # the question about a rejected job, once answered

    @property
    def is_due(self) -> bool:
        """Whether something is left to do without waiting for anyone."""
        if self.serial.status != "vision" or self.answered is not None:
            return True
        return self.tie.decision_id is None and has_ended(self.job.status)


class DesignWait:
    def __init__(self, open_store: OpenStore, bibles: BibleKeeper) -> None:
        self._open_store = open_store
        self._bibles = bibles

    def hold(self, position: Position, serial: Serial) -> Position | None:
        """Where an approved vision goes when its serial is tied to a job, else None.

        Raises `UnusableVision` now, as the vision is not asked about again later.
        """
        with self._open_store() as store:
            tied = store.design_ties.get(serial.id)
        if tied is None or tied.state == "ended":
            return None
        assert serial.design_id is not None
        self._bibles.check(serial.slug, position.episodes, serial.design_id)
        with self._open_store() as store:
            store.design_ties.save(replace(tied, state="waiting"))
        return replace(position, next=Node.DESIGN, asking=None, feedback="")

    def is_due(self, position: Position) -> bool:
        return self._held(position).is_due

    def proceed(self, position: Position) -> Position:
        """Act on how the job or the question ended; unchanged while neither has."""
        held = self._held(position)
        # Production started before the position was saved.
        if held.serial.status != "vision":
            return position.next_episode()
        if held.answered is not None:
            return self._follow(position, held, held.answered)
        if held.job.status == "approved":
            return self._start(position, held)
        if held.job.status == "rejected":
            self._ask(held)
        return position

    def _held(self, position: Position) -> _Held:
        with self._open_store() as store:
            idea = store.ideas.get(position.idea_id)
            assert idea is not None and idea.serial_id is not None
            serial = store.serials.get_by_id(idea.serial_id)
            tied = store.design_ties.get(idea.serial_id)
            assert serial is not None and tied is not None
            job = _job(store, tied)
            decision = None
            if tied.decision_id is not None:
                decision = store.decisions.get(tied.decision_id)
        if decision is not None and decision.answer is None:
            decision = None
        return _Held(serial, tied, job, decision)

    def _start(self, position: Position, held: _Held) -> Position:
        serial, name = held.serial, held.job.name
        assert serial.design_id is not None
        try:
            # The design may have been published under another name since.
            self._bibles.keep(serial.slug, position.episodes, serial.design_id, name)
        except UnusableVision as problem:
            with self._open_store() as store:
                store.design_ties.save(replace(held.tie, state="tied"))
            return replace(position, next=Node.VISION, feedback=str(problem))
        with self._open_store() as store:
            store.serials.set_design(serial.id, name)
            progress.start_production(store, serial, position.episodes)
            store.design_ties.save(replace(held.tie, state="ended"))
        return position.next_episode()

    def _ask(self, held: _Held) -> None:
        """Open the question and link it to the tie, once, in one transaction."""
        if held.tie.decision_id is not None:
            return
        with self._open_store() as store:
            opened = store.decisions.open(_question(held.serial, held.job))
            store.design_ties.save(replace(held.tie, decision_id=opened.id))

    def _follow(self, position: Position, held: _Held, answered: Decision) -> Position:
        with self._open_store() as store:
            store.design_ties.save(replace(held.tie, state="ended"))
            if answered.answer == "reject":
                progress.drop_from(store, held.serial, 0)
                return replace(position, next=Node.END)
        feedback = (
            f"The design {held.job.name} was not made. "
            "Rewrite the vision for one of the available designs."
        )
        if answered.answer == "request_changes":
            feedback += f"\n{(answered.instructions or '').strip()}"
        return replace(position, next=Node.VISION, feedback=feedback)


def _job(store: Store, tied: DesignTie) -> DesignJob:
    job = store.design_jobs.get(tied.design_job_id)
    assert job is not None  # the tie refers to it
    return job


def _question(serial: Serial, job: DesignJob) -> NewDecision:
    reason = (
        f"The serial {serial.slug} waited for the design {job.name}, "
        "which was not made.\n"
        "Approve: write the vision again with an available design.\n"
        "Request changes: write the vision again with your instructions, "
        "for example the name of a design.\n"
        "Reject: drop the serial."
    )
    # Relative to DATA_DIR.
    vision = EpisodePaths(Path(), serial.slug, "ep-01").vision
    return NewDecision(
        kind="escalation",
        subject=f"{serial.slug}: design",
        reason=reason,
        material=vision.as_posix(),
        serial_id=serial.id,
        channel_id=serial.channel_id,
    )

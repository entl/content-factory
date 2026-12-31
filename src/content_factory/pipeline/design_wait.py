"""A serial and the design job of its idea (docs/design-job.md).

The serial is tied to the job when it starts. Its director writes for that design
only, and an approved vision holds production until the job ends. All of it is
kept in the tie, so that a restart loses nothing and acting twice changes nothing.
"""

import json
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Protocol

from content_factory.design_jobs.asking import NotStartable
from content_factory.design_jobs.rules import has_ended
from content_factory.design_library.errors import UnknownDesign
from content_factory.pipeline import progress
from content_factory.pipeline.idea_designs import LibraryDesigns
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


def tie(store: Store, idea: Idea, serial: Serial, proposed: str | None) -> None:
    """Tie a serial that starts to its idea's job, unless that was rejected, or
    else to the proposed design its idea refers to.
    """
    job = store.design_jobs.latest(idea.slug)
    if job is not None and job.status != "rejected":
        store.design_ties.add(NewDesignTie(serial_id=serial.id, design_job_id=job.id))
    elif proposed is not None:
        store.design_ties.add(NewDesignTie(serial_id=serial.id, design_id=proposed))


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


class Builds(Protocol):
    def start(self, design_id: str) -> tuple[DesignJob, bool]: ...


class DesignWait:
    def __init__(
        self,
        open_store: OpenStore,
        bibles: BibleKeeper,
        library: LibraryDesigns,
        builds: Builds,
    ) -> None:
        self._open_store = open_store
        self._bibles = bibles
        self._library = library
        self._builds = builds

    def required_design(self, serial_id: int) -> RequiredDesign | None:
        """What the serial's vision has to be written for; None: a free choice."""
        with self._open_store() as store:
            tied = store.design_ties.get(serial_id)
            if tied is None or tied.state == "ended":
                return None
            job = None if tied.design_job_id is None else _job(store, tied)
        if job is None:
            return self._library_design(tied)
        if job.status == "approved":
            return ApprovedDesign(job.name)
        return DesignInTheMaking(job.name, json.dumps(job.brief, ensure_ascii=False))

    def choose(self, serial: Serial, design_id: str) -> None:
        """The owner wants the vision for that design: nothing is built yet.

        A job of the design the serial was tied to goes on without it.
        """
        with self._open_store() as store:
            tied = store.design_ties.get(serial.id)
            if tied is None:
                store.design_ties.add(
                    NewDesignTie(serial_id=serial.id, design_id=design_id)
                )
            else:
                store.design_ties.save(
                    replace(
                        tied,
                        state="tied",
                        design_job_id=None,
                        design_id=design_id,
                        decision_id=None,
                    )
                )

    def vision_note(self, serial: Serial) -> str:
        """What the question about the vision says of its design."""
        assert serial.design_id is not None
        design = self._library.find(serial.design_id)
        name = serial.design_id if design is None else design.name
        note = f"Design: {name}."
        with self._open_store() as store:
            tied = store.design_ties.get(serial.id)
            being_made = store.design_jobs.open_for_design(serial.design_id)
        unbuilt = design is not None and design.is_unbuilt
        if tied is None or tied.design_job_id is not None or not unbuilt:
            return note
        if being_made is not None:
            return f"{note} It is being made: production waits for it."
        return (
            f"{note} It is not built: approving starts a build, which uses the "
            "Claude plan, and production waits for it."
        )

    def hold(self, position: Position, serial: Serial) -> Position | None:
        """Where an approved vision goes when its serial is tied to a job, else None.

        Raises `UnusableVision` now, as the vision is not asked about again later.
        """
        with self._open_store() as store:
            tied = store.design_ties.get(serial.id)
        if tied is None or tied.state == "ended":
            return None
        assert serial.design_id is not None
        if tied.design_job_id is None:
            return self._build(position, serial, tied)
        self._bibles.check(serial.slug, position.episodes, serial.design_id)
        return self._wait(position, tied)

    def _build(
        self, position: Position, serial: Serial, tied: DesignTie
    ) -> Position | None:
        """Start the build of the approved vision's design, unless it is built."""
        assert tied.design_id is not None
        design = self._library.find(tied.design_id)
        if design is not None and design.usable:
            self._end(tied)
            return None
        assert serial.design_id is not None
        self._bibles.check(serial.slug, position.episodes, serial.design_id)
        try:
            # Asked again after a crash, it gives the same unfinished job.
            job, _ = self._builds.start(tied.design_id)
        except (NotStartable, UnknownDesign) as problem:
            self._end(tied)
            raise UnusableVision(
                f"the design {tied.design_id} cannot be built ({problem}): write "
                "the vision for one of the available designs"
            ) from None
        return self._wait(position, replace(tied, design_job_id=job.id))

    def _wait(self, position: Position, tied: DesignTie) -> Position:
        with self._open_store() as store:
            store.design_ties.save(replace(tied, state="waiting"))
        return replace(position, next=Node.DESIGN, asking=None, feedback="")

    def _library_design(self, tied: DesignTie) -> RequiredDesign | None:
        assert tied.design_id is not None
        design = self._library.find(tied.design_id)
        if design is None or design.status == "archived":
            # Archived or rejected before the vision: the director chooses.
            self._end(tied)
            return None
        if not design.is_unbuilt:
            return ApprovedDesign(design.design_id)
        brief = {"name": design.name, "description": design.description}
        return DesignInTheMaking(
            design.design_id,
            json.dumps({**brief, "brief": design.brief}, ensure_ascii=False),
            untrusted=design.origin == "researcher",
        )

    def _end(self, tied: DesignTie) -> None:
        with self._open_store() as store:
            store.design_ties.save(replace(tied, state="ended"))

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
    assert tied.design_job_id is not None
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

"""One class per step: what it asks of its role and services.

A step returns its `Outcome` and, in `record`, the changes that follow from it.
It knows nothing of rounds or of what comes next.
"""

from dataclasses import dataclass
from pathlib import Path
from typing import ClassVar

from content_factory.episode_files import InputError, load_captions, load_shots
from content_factory.pipeline import progress
from content_factory.pipeline.delivery import Delivery
from content_factory.pipeline.outcome import Outcome, Verdict, storable
from content_factory.pipeline.ports import (
    BibleKeeper,
    Casting,
    Clock,
    DesignCatalog,
    DraftState,
    EpisodeBrief,
    Filming,
    IdeaBrief,
    Publisher,
    RequiredDesign,
    Roles,
    Services,
    SoundService,
    UnknownDraft,
    UnknownPurchase,
    UnusableVision,
    VisionBrief,
    VoiceService,
)
from content_factory.pipeline.position import Piece
from content_factory.pipeline.script_checks import ScriptChecks
from content_factory.pipeline.vision_document import (
    MAX_EPISODES,
    MIN_EPISODES,
    VisionDocument,
)
from content_factory.production.episode import EpisodePaths
from content_factory.production.ports import InvalidAgentResult
from content_factory.storage.records import Episode, Idea, Serial, Step
from content_factory.storage.repositories import Store

_REDOABLE = (*Piece, "post_production")


@dataclass(frozen=True)
class Job:
    """One step run's work."""

    data_dir: Path
    idea: Idea
    serial: Serial | None
    episode: Episode | None
    feedback: str
    take: int
    rebuy: tuple[str, ...]
    send_again: bool
    run_id: int
    fresh: bool  # False: an earlier call already did some or all of the work
    design: RequiredDesign | None = None  # what a vision has to be written for

    @property
    def idea_file(self) -> Path:
        return self.data_dir / self.idea.path

    @property
    def paths(self) -> EpisodePaths:
        """Before the first episode, only the serial's paths are meaningful."""
        number = 1 if self.episode is None else self.episode.number
        return EpisodePaths(self.data_dir, self.idea.slug, f"ep-{number:02d}")


class StepHandler:
    step: ClassVar[Step]

    def work(self, job: Job) -> Outcome:
        raise NotImplementedError

    def record(self, store: Store, job: Job, outcome: Outcome) -> None:
        """Nothing changes besides the step run."""


class SafetyCheckStep(StepHandler):
    step = "safety_check"

    def __init__(self, roles: Roles) -> None:
        self._checker = roles.safety_checker

    def work(self, job: Job) -> Outcome:
        result = self._checker.check(
            IdeaBrief(job.idea_file, job.feedback, job.idea.origin)
        )
        if result.passed:
            return Outcome()
        return Outcome(Verdict.REJECTED, result.reason)


class VisionStep(StepHandler):
    step = "vision"

    def __init__(self, roles: Roles, casting: Casting) -> None:
        self._director = roles.director
        self._casting = casting

    def work(self, job: Job) -> Outcome:
        # Read before the director runs, so that no run is spent without it.
        voices = self._casting.voice_list()
        vision = self._director.vision(
            VisionBrief(
                job.idea_file, job.paths, job.feedback, job.idea.origin, job.design
            )
        )
        if not MIN_EPISODES <= vision.episodes <= MAX_EPISODES:
            raise InvalidAgentResult(
                f"a serial has {MIN_EPISODES} to {MAX_EPISODES} episodes, "
                f"not {vision.episodes}"
            )
        if storable(vision.design_id) != vision.design_id:
            raise InvalidAgentResult("the design's name holds unusable characters")
        try:
            document = VisionDocument.read(
                job.paths.vision, vision.episodes, vision.design_id
            )
        except UnusableVision as problem:
            raise InvalidAgentResult(str(problem)) from None
        unknown = voices.problem(document.speakers)
        if unknown is not None:
            raise InvalidAgentResult(f"vision.md: {unknown}")
        return Outcome(episodes=vision.episodes, design_id=vision.design_id)

    def record(self, store: Store, job: Job, outcome: Outcome) -> None:
        if outcome.verdict is Verdict.DONE:
            assert job.serial is not None and outcome.design_id is not None
            store.serials.set_design(job.serial.id, outcome.design_id)


class _EpisodeStep(StepHandler):
    def __init__(self, designs: DesignCatalog) -> None:
        self._designs = designs

    def _brief(self, job: Job) -> EpisodeBrief:
        assert job.serial is not None and job.serial.design_id is not None
        design = self._designs.design(job.serial.design_id)
        return EpisodeBrief(job.paths, design, job.feedback)


class ScriptStep(_EpisodeStep):
    step = "script"

    _VERDICTS: ClassVar = {
        "approve": Verdict.DONE,
        "revise": Verdict.REJECTED,
        "doubt": Verdict.DOUBT,
    }

    def __init__(
        self,
        roles: Roles,
        voice: VoiceService,
        casting: Casting,
        designs: DesignCatalog,
    ) -> None:
        super().__init__(designs)
        self._writer = roles.script_writer
        self._director = roles.director
        self._checks = ScriptChecks(voice, casting)

    def work(self, job: Job) -> Outcome:
        brief = self._brief(job)
        self._writer.write(brief)
        problem = self._checks.problem(brief.paths)
        if problem is not None:
            return Outcome(Verdict.REJECTED, problem)
        review = self._director.review_script(brief)
        return Outcome(self._VERDICTS[review.verdict], review.feedback)


class VoiceStep(_EpisodeStep):
    step = "voice"

    def __init__(
        self,
        roles: Roles,
        voice: VoiceService,
        bibles: BibleKeeper,
        designs: DesignCatalog,
    ) -> None:
        super().__init__(designs)
        self._producer = roles.sound_producer
        self._delivery = Delivery(roles.sound_producer)
        self._voice = voice
        self._bibles = bibles

    def work(self, job: Job) -> Outcome:
        brief = self._brief(job)
        # Every accepted script passes here, whether the director or the owner
        # accepted it. Adding it again changes nothing.
        assert job.episode is not None
        self._bibles.add_episode(job.paths, job.episode.number)
        if not self._delivery.prepare(brief, job.take):
            return Outcome(
                Verdict.REJECTED,
                "the retake changed nothing, so no voice was bought",
            )
        try:
            self._voice.buy(job.paths, job.take, frozenset(job.rebuy))
        except UnknownPurchase as unknown:
            return Outcome(Verdict.UNKNOWN, str(unknown), requests=unknown.requests)
        retake = self._producer.judge_take(brief)
        if retake is None:
            return Outcome()
        return Outcome(Verdict.REJECTED, retake)


class SfxStep(_EpisodeStep):
    step = "sfx"

    def __init__(self, sounds: SoundService, designs: DesignCatalog) -> None:
        super().__init__(designs)
        self._sounds = sounds

    def work(self, job: Job) -> Outcome:
        try:
            self._sounds.make(self._brief(job), frozenset(job.rebuy))
        except UnknownPurchase as unknown:
            return Outcome(Verdict.UNKNOWN, str(unknown), requests=unknown.requests)
        return Outcome()


def _film(
    filming: Filming, brief: EpisodeBrief, name: str, failed_check: Verdict
) -> Outcome:
    """Render and check; `failed_check` says whether the video can be accepted."""
    # An interrupted run of this step may have left a half-made render.
    filming.renderer.discard(brief.paths, name)
    render = filming.renderer.render(brief.paths, brief.design, name)
    if not render.succeeded:
        return Outcome(Verdict.FIX, render.feedback)
    check = filming.checker.check(brief.paths)
    if not check.passed:
        return Outcome(failed_check, check.feedback(brief.paths))
    return Outcome()


def _cue_problem(paths: EpisodePaths) -> str | None:
    """What is wrong with the cue files, which would waste a render."""
    problems = []
    for load in (load_captions, load_shots):
        try:
            load(paths.episode)
        except InputError as error:
            problems.append(str(error))
    return "; ".join(problems) or None


class AnimationStep(_EpisodeStep):
    step = "animation"

    def __init__(self, roles: Roles, silent: Filming, designs: DesignCatalog) -> None:
        super().__init__(designs)
        self._animator = roles.animator
        self._silent = silent

    def work(self, job: Job) -> Outcome:
        brief = self._brief(job)
        self._animator.animate(brief)
        name = f"silent-{job.run_id}"
        problem = _cue_problem(brief.paths)
        if problem is not None:
            # An interrupted run of this step may have left a half-made render.
            self._silent.renderer.discard(brief.paths, name)
            return Outcome(Verdict.FIX, problem)
        return _film(self._silent, brief, name, Verdict.FIX)


class PostProductionStep(_EpisodeStep):
    step = "post_production"

    def __init__(self, roles: Roles, final: Filming, designs: DesignCatalog) -> None:
        super().__init__(designs)
        self._producer = roles.post_producer
        self._final = final

    def work(self, job: Job) -> Outcome:
        brief = self._brief(job)
        self._producer.finish(brief)
        return _film(self._final, brief, f"final-{job.run_id}", Verdict.FIX_VIDEO)


class FinalReviewStep(_EpisodeStep):
    step = "final_review"

    def __init__(self, roles: Roles, designs: DesignCatalog, clock: Clock) -> None:
        super().__init__(designs)
        self._director = roles.director
        self._clock = clock

    def work(self, job: Job) -> Outcome:
        review = self._director.review_video(self._brief(job))
        if review.verdict == "approve":
            return Outcome()
        if review.verdict == "doubt":
            return Outcome(Verdict.DOUBT, review.notes)
        if review.redo not in _REDOABLE:
            raise InvalidAgentResult("a fix verdict does not say what to redo")
        return Outcome(Verdict.FIX_VIDEO, review.notes, redo=review.redo)

    def record(self, store: Store, job: Job, outcome: Outcome) -> None:
        if outcome.verdict is Verdict.DONE:
            assert job.episode is not None
            store.episodes.change_status(job.episode.id, "approved", self._clock())


class PublishingStep(StepHandler):
    step = "publishing"

    def __init__(self, publisher: Publisher, clock: Clock) -> None:
        self._publisher = publisher
        self._clock = clock

    def work(self, job: Job) -> Outcome:
        # The running step run records that a draft is about to be sent. Only
        # the owner's "send again" may skip asking, and only the first time.
        try:
            if not (job.fresh and job.send_again):
                found = self._publisher.find_draft(job.paths)
                if found.state is DraftState.SENT:
                    return Outcome(post_id=found.post_id)
                if found.state is DraftState.UNKNOWN:
                    return Outcome(Verdict.UNKNOWN, found.reason)
            return Outcome(post_id=self._publisher.send_draft(job.paths))
        except UnknownDraft as unknown:
            return Outcome(Verdict.UNKNOWN, str(unknown))

    def record(self, store: Store, job: Job, outcome: Outcome) -> None:
        if outcome.verdict is Verdict.DONE:
            assert job.serial is not None and job.episode is not None
            progress.record_draft(
                store, job.serial, job.episode.id, outcome.post_id, self._clock()
            )


def step_handlers(
    roles: Roles, services: Services, clock: Clock
) -> dict[Step, StepHandler]:
    designs = services.designs
    handlers: tuple[StepHandler, ...] = (
        SafetyCheckStep(roles),
        VisionStep(roles, services.casting),
        ScriptStep(roles, services.voice, services.casting, designs),
        VoiceStep(roles, services.voice, services.bibles, designs),
        SfxStep(services.sounds, designs),
        AnimationStep(roles, services.silent, designs),
        PostProductionStep(roles, services.final, designs),
        FinalReviewStep(roles, designs, clock),
        PublishingStep(services.publisher, clock),
    )
    return {handler.step: handler for handler in handlers}

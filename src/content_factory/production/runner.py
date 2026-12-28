"""The order of the steps, the rounds, the saving and the owner's question."""

import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass

from content_factory.errors import VoiceError
from content_factory.production.episode import Design, EpisodePaths
from content_factory.production.ports import (
    Declined,
    Owner,
    PlanReached,
    Renderer,
    RenderNotStarted,
    RunStore,
    StepFailed,
    VideoChecker,
    VoiceShop,
)
from content_factory.production.state import Outcome, RunState, Stage
from content_factory.production.steps import Steps


@dataclass(frozen=True)
class Runner:
    paths: EpisodePaths
    design: Design
    store: RunStore
    owner: Owner
    steps: Steps
    voice: VoiceShop
    renderer: Renderer
    checker: VideoChecker

    def run(self, state: RunState) -> None:
        """Do the remaining work until the run is finished or cannot go on.

        The state says afterwards how it ended, and is saved.
        """
        handlers: dict[Stage, Callable[[RunState], None]] = {
            Stage.VISION: self._vision,
            Stage.SCRIPT: self._script,
            Stage.SCRIPT_REVIEW: self._script_review,
            Stage.VOICE: self._voice,
            Stage.SFX: self._sfx,
            Stage.ANIMATION: self._animation,
            Stage.POST_PRODUCTION: self._post_production,
            Stage.RENDER: self._render,
            Stage.CHECKS: self._checks,
            Stage.FINAL_REVIEW: self._final_review,
        }
        try:
            while not state.finished:
                self.owner.tell(f"Step: {state.stage}")
                handlers[state.stage](state)
                self.store.save(state)
        except PlanReached as error:
            state.pause(str(error), error.resets_at, error.reset_text)
        except Declined as error:
            state.end(Outcome.DECLINED, str(error))
        except (StepFailed, VoiceError, OSError) as error:
            state.end(Outcome.FAILED, str(error))
        self.store.save(state)

    def _vision(self, state: RunState) -> None:
        verdict = self.steps.vision.run(self.paths, self.design, state.idea)
        if verdict.decision == "stop":
            state.stop(verdict.notes)
        else:
            state.move_to(Stage.SCRIPT)

    def _script(self, state: RunState) -> None:
        self.steps.script.run(self.paths, self.design, state.feedback)
        state.move_to(Stage.SCRIPT_REVIEW)

    def _script_review(self, state: RunState) -> None:
        feedback = self.steps.script_review.run(self.paths, self.design)
        if feedback is None:
            state.approve_script()
        else:
            state.reject_script(feedback)

    def _voice(self, state: RunState) -> None:
        quote = self.voice.quote()
        # Saved before buying, so that the report counts an interrupted take.
        state.remember_voice_rows(quote.rows)
        self.store.save(state)
        if quote.unresolved:
            names = ", ".join(f"rows[{line}]" for line in quote.unresolved)
            raise StepFailed(
                f"{names} may already have been paid for, but no usable response is "
                "saved. To send again, which may charge again, run: content-factory "
                f"voice {self.paths.slug} {self.paths.episode_id} --resend"
            )
        if quote.to_buy:
            self.owner.tell(
                f"The voice take needs about {quote.credits} credits "
                f"for {len(quote.to_buy)} rows.\n"
                f"VOICE_MAX_CREDITS_PER_TAKE: {quote.max_credits_per_take}\n"
                f"ELEVENLABS_MONTHLY_CREDITS: {quote.monthly_credits}\n"
                f"Vision: {self.paths.vision}\n"
                f"Script: {self.paths.script}\n"
                f"Lines: {self.paths.lines}"
            )
            if not self.owner.confirm("Buy the voice? Type yes to continue: "):
                raise Declined("the voice purchase was not confirmed")
        self.voice.buy(quote.to_buy)
        state.move_to(Stage.SFX)

    def _sfx(self, state: RunState) -> None:
        self.steps.sfx.run(self.paths, self.design, state.feedback)
        state.move_to(Stage.ANIMATION)

    def _animation(self, state: RunState) -> None:
        self.steps.animation.run(self.paths, self.design, state.feedback)
        state.move_to(Stage.POST_PRODUCTION)

    def _post_production(self, state: RunState) -> None:
        self.steps.post_production.run(self.paths, self.design, state.feedback)
        state.move_to(Stage.RENDER)

    def _render(self, state: RunState) -> None:
        if state.rendering:  # the process was killed during a render
            self.renderer.discard(self.paths, state.rendering)
            state.end_render(None, False)
        name = f"render-{uuid.uuid4().hex[:12]}"
        state.begin_render(name)
        self.store.save(state)
        start = time.monotonic()
        succeeded = False
        try:
            result = self.renderer.render(self.paths, self.design, name)
            succeeded = result.succeeded
        except RenderNotStarted:
            state.cancel_render()
            raise
        finally:
            if state.rendering:
                state.end_render(round(time.monotonic() - start, 3), succeeded)
                self.store.save(state)
        if succeeded:
            state.move_to(Stage.CHECKS)
        else:
            state.fix_video(result.feedback)

    def _checks(self, state: RunState) -> None:
        result = self.checker.check(self.paths)
        state.checks = result.checks
        if result.passed:
            state.move_to(Stage.FINAL_REVIEW)
            return
        failed = "\n".join(
            f"{check.id}: {check.message or check.measured}"
            for check in result.checks
            if check.status == "fail"
        )
        state.fix_video(
            f"The automatic checks failed. Report: "
            f"{self.paths.check_folder / 'report.json'}\n{failed}"
        )

    def _final_review(self, state: RunState) -> None:
        verdict = self.steps.final_review.run(self.paths, self.design)
        if verdict.decision == "approve":
            state.approve()
        elif verdict.decision == "fix":
            state.fix_video(verdict.notes)
        else:
            state.stop(verdict.notes)

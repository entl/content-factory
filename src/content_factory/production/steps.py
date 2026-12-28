"""The agent steps.

Each gets the episode's paths, the design and any feedback, and returns its
result. None of them reads run state, asks the owner or decides what comes next.
"""

import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from content_factory.errors import VoiceError
from content_factory.files import write_atomically
from content_factory.lines import CUES, Row, read_lines
from content_factory.production.episode import Design, EpisodePaths
from content_factory.production.ports import Agent, Quote, StepFailed
from content_factory.production.roles import (
    ANIMATOR,
    DIRECTOR,
    POST_PRODUCER,
    SCRIPT_WRITER,
    SOUND_PRODUCER,
)

SOUND_SOURCES = ("library", "code")

# What the automatic checks read (docs/episode-files.md).
_CUE_FORMATS = (
    "captions.json is an array of "
    '{"start": <seconds>, "end": <seconds>, "text": <spoken words>} and '
    'shots.json an array of {"id": <text>, "start": <seconds>, "end": <seconds>}.'
)


def _schema(**properties: dict[str, Any]) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


_TEXT = {"type": "string"}
_SUMMARY = _schema(summary=_TEXT)
_VISION = _schema(decision={"enum": ["done", "stop"]}, reason=_TEXT)
_SCRIPT_REVIEW = _schema(decision={"enum": ["approve", "revise"]}, feedback=_TEXT)
_FINAL_REVIEW = _schema(decision={"enum": ["approve", "fix", "stop"]}, notes=_TEXT)
_SOUNDS = _schema(
    sounds={
        "type": "array",
        "items": _schema(
            row={"type": "integer"}, file=_TEXT, source={"enum": list(SOUND_SOURCES)}
        ),
    }
)


def _task(
    assignment: str,
    paths: EpisodePaths,
    design: Design,
    *details: str,
    feedback: str = "",
) -> str:
    lines = [
        assignment,
        "",
        f"Serial folder: {paths.serial}",
        f"Episode folder: {paths.episode}",
        f"Run folder, do not touch: {paths.run}",
        f"Design instructions: {design.instructions}",
        f"Design kit: {design.kit}",
        f"Content policy: {paths.policy}",
        f"Playbook folder: {paths.playbook}",
        f"Shared sound library: {paths.sound_library}",
        *details,
    ]
    if feedback:
        lines += ["", "Feedback to act on:", feedback]
    return "\n".join(lines) + "\n"


def _require(path: Path, step: str) -> None:
    if not path.is_file():
        raise StepFailed(f"{step} did not write {path}")


@dataclass(frozen=True)
class Verdict:
    decision: str
    notes: str


class VisionStep:
    def __init__(self, agent: Agent) -> None:
        self._agent = agent

    def run(self, paths: EpisodePaths, design: Design, idea: str) -> Verdict:
        task = _task(
            "Write the vision of a serial that has one episode, from the idea below.",
            paths,
            design,
            f"Write it to: {paths.vision}",
            f"Data folder, to find a narrator voice the owner uses: {paths.data_dir}",
            "",
            "The idea:",
            idea,
        )
        result = self._agent.run(DIRECTOR, task, _VISION)
        if result["decision"] != "stop":
            _require(paths.vision, "the director")
        return Verdict(result["decision"], result["reason"])


class ScriptStep:
    def __init__(self, agent: Agent, max_credits_per_take: int) -> None:
        self._agent = agent
        self._max_credits = max_credits_per_take

    def run(self, paths: EpisodePaths, design: Design, feedback: str) -> None:
        task = _task(
            "Write the script of this episode.",
            paths,
            design,
            f"Vision: {paths.vision}",
            f"Write the script, with its shot table, to: {paths.script}",
            f"Write the spoken lines and cues to: {paths.lines}",
            f"Credit limit of one voice take: {self._max_credits} "
            "(one credit per character of spoken text, audio tags included)",
            feedback=feedback,
        )
        self._agent.run(SCRIPT_WRITER, task, _SUMMARY)


class ScriptReviewStep:
    def __init__(self, agent: Agent, price: Callable[[], Quote]) -> None:
        self._agent = agent
        self._price = price

    def run(self, paths: EpisodePaths, design: Design) -> str | None:
        """None when approved, otherwise the feedback for the next script."""
        problem = self._problem(paths)
        if problem:
            return problem
        task = _task(
            "Review the script of this episode: approve it or ask for a revision.",
            paths,
            design,
            f"Vision: {paths.vision}",
            f"Script: {paths.script}",
            f"Spoken lines and cues: {paths.lines}",
        )
        result = self._agent.run(DIRECTOR, task, _SCRIPT_REVIEW)
        if result["decision"] == "approve":
            return None
        return str(result["feedback"]) or "the director rejected the script"

    def _problem(self, paths: EpisodePaths) -> str | None:
        """What code alone can tell is wrong, so that no director run is needed."""
        if not paths.script.is_file():
            return f"{paths.script} is missing"
        try:
            read_lines(paths.lines)
        except VoiceError as error:
            return str(error)
        quote = self._price()
        if quote.take_credits > quote.max_credits_per_take:
            return (
                f"the take needs {quote.take_credits} credits, more than the limit "
                f"of {quote.max_credits_per_take}; shorten the spoken lines"
            )
        return None


class SfxStep:
    def __init__(self, agent: Agent) -> None:
        self._agent = agent

    def run(self, paths: EpisodePaths, design: Design, feedback: str) -> None:
        task = _task(
            "Provide a sound file inside the episode folder for every SFX and MUSIC "
            "row of the lines file.",
            paths,
            design,
            f"Script: {paths.script}",
            f"Spoken lines and cues: {paths.lines}",
            f"Voice timings: {paths.public / 'lines_timed.json'}",
            "In the result, `row` is the index in `rows`, counted from 0, and `file` "
            "is the path relative to the episode folder.",
            feedback=feedback,
        )
        sounds = self._agent.run(SOUND_PRODUCER, task, _SOUNDS)["sounds"]
        self._check(paths, sounds)
        content = json.dumps(sounds, ensure_ascii=False, indent=2) + "\n"
        write_atomically(paths.sfx_cues, content.encode())

    def _check(self, paths: EpisodePaths, sounds: list[dict[str, Any]]) -> None:
        try:
            rows: list[Row] = read_lines(paths.lines)
        except VoiceError as error:
            raise StepFailed(str(error)) from None
        cues = {row.line for row in rows if row.type in CUES}
        uncovered = sorted(cues - {sound["row"] for sound in sounds})
        if uncovered:
            listed = ", ".join(f"rows[{line}]" for line in uncovered)
            raise StepFailed(f"no sound for {listed}")
        episode = paths.episode.resolve()
        for sound in sounds:
            if sound["source"] not in SOUND_SOURCES:
                raise StepFailed(f"a sound has the source {sound['source']!r}")
            if not _is_file_inside(episode, sound["file"]):
                raise StepFailed(
                    f"not a sound file in the episode folder: {sound['file']!r}"
                )


def _is_file_inside(folder: Path, name: str) -> bool:
    try:
        file = (folder / name).resolve()
    except ValueError:  # a null byte
        return False
    return file.is_relative_to(folder) and file.is_file()


class AnimationStep:
    def __init__(self, agent: Agent) -> None:
        self._agent = agent

    def run(self, paths: EpisodePaths, design: Design, feedback: str) -> None:
        task = _task(
            "Animate this episode: write the episode sources the design asks for.",
            paths,
            design,
            f"Script and shot table: {paths.script}",
            f"Voice files: {paths.public}",
            f"Sound cues: {paths.sfx_cues}",
            f"Write the caption cues to: {paths.public / 'captions.json'}",
            f"Write the shot timings to: {paths.public / 'shots.json'}",
            _CUE_FORMATS,
            feedback=feedback,
        )
        self._agent.run(ANIMATOR, task, _SUMMARY)


class PostProductionStep:
    def __init__(self, agent: Agent) -> None:
        self._agent = agent

    def run(self, paths: EpisodePaths, design: Design, feedback: str) -> None:
        task = _task(
            "Finish the sound cues and levels, and write the post package.",
            paths,
            design,
            f"Script: {paths.script}",
            f"Voice files: {paths.public}",
            f"Sound cues: {paths.sfx_cues}",
            f"Write the description and hashtags to: {paths.post}",
            feedback=feedback,
        )
        self._agent.run(POST_PRODUCER, task, _SUMMARY)
        _require(paths.post, "the post-producer")


class FinalReviewStep:
    def __init__(self, agent: Agent) -> None:
        self._agent = agent

    def run(self, paths: EpisodePaths, design: Design) -> Verdict:
        task = _task(
            "Do the final review of the rendered video: approve it, ask for a fix "
            "that animation or post-production can make, or stop.",
            paths,
            design,
            f"Script and shot table: {paths.script}",
            f"Video: {paths.video}",
            f"Sample frames, three of every shot: {paths.check_folder / 'frames'}",
            f"Automatic check report: {paths.check_folder / 'report.json'}",
            f"Post package: {paths.post}",
        )
        result = self._agent.run(DIRECTOR, task, _FINAL_REVIEW)
        return Verdict(result["decision"], result["notes"])


@dataclass(frozen=True)
class Steps:
    vision: VisionStep
    script: ScriptStep
    script_review: ScriptReviewStep
    sfx: SfxStep
    animation: AnimationStep
    post_production: PostProductionStep
    final_review: FinalReviewStep

    @classmethod
    def of(
        cls, agent: Agent, price: Callable[[], Quote], max_credits_per_take: int
    ) -> "Steps":
        return cls(
            VisionStep(agent),
            ScriptStep(agent, max_credits_per_take),
            ScriptReviewStep(agent, price),
            SfxStep(agent),
            AnimationStep(agent),
            PostProductionStep(agent),
            FinalReviewStep(agent),
        )

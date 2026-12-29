"""The sound producer of the pipeline, as an agent role. It cannot hear audio."""

from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from typing import Any

from content_factory.files import write_atomically
from content_factory.pipeline.ports import AgentFactory, EpisodeBrief
from content_factory.pipeline.role_inputs import required_text
from content_factory.pipeline.sfx_plan import (
    MAX_SECONDS,
    MIN_SECONDS,
    Cue,
    FindCue,
    LibraryCue,
    MadeCue,
)
from content_factory.production.episode import EpisodePaths
from content_factory.production.ports import InvalidAgentResult
from content_factory.production.roles import SOUND_PRODUCER
from content_factory.production.schema import object_schema

_TEXT = {"type": "string"}
_JUDGEMENT = object_schema(retake={"type": "boolean"}, reason=_TEXT)
_PROPOSAL = object_schema(
    rows={
        "type": "array",
        "items": object_schema(row={"type": "integer"}, text=_TEXT),
    }
)
_PLAN = object_schema(
    sounds={
        "type": "array",
        "items": object_schema(
            row={"type": "integer"},
            kind={"enum": ["library", "made", "find"]},
            file=_TEXT,
            query=_TEXT,
            prompt=_TEXT,
            seconds={"type": "number"},
        ),
    }
)


class RoleSoundProducer:
    def __init__(self, agents: AgentFactory) -> None:
        self._agents = agents

    def judge_take(self, brief: EpisodeBrief) -> str | None:
        paths = brief.paths
        read = (
            paths.public / "words.json",
            paths.public / "lines_timed.json",
            paths.lines,
            paths.script,
        )
        for path in read:
            required_text(path, paths.data_dir)
        lines = [
            f"Judge the voice take of episode {paths.episode_id}.",
            "You cannot hear the audio. Judge only from these files:",
            *(f"- {path}" for path in read),
            "Change no files. Answer whether one retake is needed, and if so why.",
        ]
        if brief.feedback:
            lines += ["", "Feedback this take was meant to address:", brief.feedback]
        with _kept(paths):
            result = self._run(brief, lines, _JUDGEMENT)
        if not result["retake"]:
            return None
        reason = str(result["reason"])
        if not reason.strip():
            raise InvalidAgentResult("the sound producer asked for a retake, not why")
        return reason

    def revise_lines(self, brief: EpisodeBrief) -> Mapping[int, str]:
        paths = brief.paths
        lines = [
            f"Propose new delivery for the voice of episode {paths.episode_id}.",
            f"Spoken lines: {paths.lines}",
            f"Script: {paths.script}",
            f"Voice timings: {paths.public / 'lines_timed.json'}",
            (
                "Answer with the new text of each row to change; `row` is the index "
                "in `rows`, counted from 0. Change only [audio tags] and punctuation: "
                "every word stays exactly as it is, in order and in its case. "
                "Change no files."
            ),
            "",
            "Feedback to act on:",
            brief.feedback,
        ]
        with _kept(paths) as edited:
            result = self._run(brief, lines, _PROPOSAL)
        if edited:
            raise InvalidAgentResult("the sound producer changed lines.json itself")
        texts = {each["row"]: each["text"] for each in result["rows"]}
        if len(texts) != len(result["rows"]):
            raise InvalidAgentResult("the proposal names a row twice")
        return texts

    def plan_sfx(self, brief: EpisodeBrief) -> Sequence[Cue]:
        paths = brief.paths
        with _kept(paths):
            result = self._run(brief, _plan_task(brief), _PLAN)
        return tuple(_cue(each) for each in result["sounds"])

    def _run(self, brief: EpisodeBrief, task: list[str], schema: dict[str, Any]) -> Any:
        paths = brief.paths
        required_text(paths.policy, paths.data_dir)
        agent = self._agents(working_folder=paths.episode, run_id=paths.slug)
        details = [
            "",
            f"Design instructions: {brief.design.instructions}",
            f"Content policy: {paths.policy}",
            f"Playbook folder: {paths.playbook}",
        ]
        return agent.run(SOUND_PRODUCER, "\n".join(task + details) + "\n", schema)


@contextmanager
def _kept(paths: EpisodePaths) -> Iterator[list[str]]:
    """Only code writes lines.json: an agent's edit is undone and listed."""
    before = paths.lines.read_bytes()
    edited: list[str] = []
    try:
        yield edited
    finally:
        if not paths.lines.is_file() or paths.lines.read_bytes() != before:
            write_atomically(paths.lines, before)
            edited.append(paths.lines.name)


def _plan_task(brief: EpisodeBrief) -> list[str]:
    paths = brief.paths
    lines = [
        f"Plan the sounds of episode {paths.episode_id}.",
        f"Script: {paths.script}",
        f"Spoken lines and cues: {paths.lines}",
        f"Voice timings: {paths.public / 'lines_timed.json'}",
        f"Shared sound library: {paths.sound_library}",
        "",
        (
            "Give exactly one entry for each SFX and MUSIC row and no other rows; "
            "`row` is the index in `rows`, counted from 0. Fill the fields your kind "
            "does not use with an empty text or 0."
        ),
        "- kind `library`: `file` is a file name in the sound library",
        (
            "- kind `made`: `file` is a sound you made with code, relative to the "
            "episode folder"
        ),
        (
            "- kind `find`, only when neither of those is possible: `query` for a "
            "sound search, `prompt` for a sound generator and `seconds` from "
            f"{MIN_SECONDS} to {MAX_SECONDS}"
        ),
        (
            "Sounds are .mp3 or .wav. Never download or buy anything and never write "
            "to the library: code does that. You have no API key."
        ),
    ]
    if brief.feedback:
        lines += ["", "Feedback to act on:", brief.feedback]
        if paths.sfx_cues.is_file():
            lines += [
                "",
                (
                    f"The current sounds are listed in {paths.sfx_cues}. A file in "
                    "public/sfx/ has the same name in the library. Keep the sounds "
                    "that were not criticised."
                ),
            ]
    return lines


def _cue(entry: Mapping[str, Any]) -> Cue:
    row = entry["row"]
    if entry["kind"] == "library":
        return LibraryCue(row, entry["file"])
    if entry["kind"] == "made":
        return MadeCue(row, entry["file"])
    return FindCue(row, entry["query"], entry["prompt"], entry["seconds"])

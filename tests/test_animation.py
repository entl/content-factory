"""The animator role and the animation step of the pipeline."""

import json
import subprocess
import sys
from functools import partial
from pathlib import Path
from typing import Any

import pytest
from fakes import Fake, answer
from pipeline_fakes import (
    Factory,
    FakeChecker,
    FakeRenderer,
    FakeRoles,
    FakeVoice,
)

from content_factory import agent_run
from content_factory.agent_run import run_role
from content_factory.episode_files import CUE_FORMATS
from content_factory.ffmpeg import find_tools, probe
from content_factory.pipeline.animator import RoleAnimator
from content_factory.pipeline.ports import EpisodeBrief, Filming
from content_factory.production.claude_agent import ClaudeAgent
from content_factory.production.designs import DesignFolders
from content_factory.production.episode import Design, EpisodePaths
from content_factory.production.ports import RenderResult, StepFailed
from content_factory.production.render_command import CommandRenderer, RenderMode
from content_factory.production.video_checker import ReportingVideoChecker
from content_factory.settings import Secret
from content_factory.video_check import check_silent_video

SOUNDS_NOTE = "made at the same time: neither wait for them nor depend on them"
MAKE_ASSETS = "first make the serial assets (characters, places, props)"
REUSE_ASSETS = "Add only what is missing and leave existing ones unchanged."
ONLY_WHAT_IT_NEEDS = "Change only what it needs:"


def task_of(
    fake: Fake,
    folder: Path,
    monkeypatch: pytest.MonkeyPatch,
    episode: str = "ep-01",
    feedback: str = "",
) -> tuple[str, EpisodePaths, Design, dict[str, Any]]:
    paths = EpisodePaths(folder / "data", "fox", episode)
    paths.policy.parent.mkdir(parents=True)
    paths.policy.write_text("An invented rule.", encoding="utf-8")
    paths.serial.mkdir(parents=True)
    design = Design(paths.data_dir / "designs" / "v6", ("render",))
    monkeypatch.setattr(agent_run, "CLAUDE", fake.program)
    fake.set(answer(structured_output={"summary": "animated"}))
    agents = partial(ClaudeAgent, run_role, data_dir=paths.data_dir)

    RoleAnimator(agents).animate(EpisodeBrief(paths, design, feedback))

    (call,) = fake.runs()
    return call["stdin"], paths, design, call


def test_the_task_of_the_first_episode(
    fake: Fake, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    task, paths, design, call = task_of(fake, tmp_path, monkeypatch)

    public = paths.episode / "public"
    for path in (
        design.instructions,
        design.kit,
        paths.policy,
        paths.playbook,
        paths.script,
        paths.lines,
        public / "voice.mp3",
        public / "words.json",
        paths.assets,
        paths.episode / "src",
        public / "captions.json",
        public / "shots.json",
    ):
        assert str(path) in task
    assert CUE_FORMATS in task
    assert MAKE_ASSETS in task and SOUNDS_NOTE in task
    assert "without any SFX file" in task
    assert REUSE_ASSETS not in task and ONLY_WHAT_IT_NEEDS not in task
    assert Path(call["cwd"]) == paths.serial
    assert "--tools" not in call["arguments"]  # not a web role


def test_the_task_of_a_later_episode(
    fake: Fake, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    task, *_ = task_of(fake, tmp_path, monkeypatch, episode="ep-02")

    assert REUSE_ASSETS in task and MAKE_ASSETS not in task


def test_the_task_of_a_fix_round(
    fake: Fake, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    task, *_ = task_of(fake, tmp_path, monkeypatch, feedback="The fox is blue.")

    assert "The fox is blue." in task and ONLY_WHAT_IT_NEEDS in task


@pytest.fixture
def factory(database: Secret, tmp_path: Path) -> Factory:
    return Factory(database, tmp_path)


def stop_after_episode_one(factory: Factory) -> None:
    factory.world.answers["write:ep-02"] = [StepFailed("enough")]


def calls_of_episode_one(factory: Factory, *names: str) -> list[str]:
    return [
        each.split(":")[0]
        for each in factory.world.calls(*names)
        if each.endswith(":ep-01")
    ]


def feedback_to_the_animator(factory: Factory) -> list[str]:
    return [
        each["feedback"]
        for each in factory.world.log.read()
        if each["call"] == "animate" and each["episode"] == "ep-01"
    ]


class BadCues(FakeRoles):
    """An animator whose first attempt at the cue files goes wrong."""

    missing: tuple[str, ...] = ()
    invalid: tuple[str, ...] = ()
    attempts = 0

    def animate(self, brief: EpisodeBrief) -> None:
        super().animate(brief)
        self.attempts += 1
        if self.attempts == 1:
            for name in self.missing:
                (brief.paths.public / name).unlink()
            for name in self.invalid:
                (brief.paths.public / name).write_text("{}", encoding="utf-8")


class RecordingRenderer(FakeRenderer):
    def discard(self, paths: EpisodePaths, name: str) -> None:
        self.world.log.add({"call": "discard", "episode": paths.episode_id})


def test_bad_cue_files_still_remove_a_half_made_render(factory: Factory) -> None:
    roles = BadCues(factory.world)
    roles.missing = ("captions.json",)
    factory.roles = roles
    stop_after_episode_one(factory)
    silent = Filming(
        RecordingRenderer(factory.world, "silent_render"),
        FakeChecker(factory.world, "silent_check"),
    )
    factory.approve_vision()
    factory.pipeline(services=factory.pipeline_services(silent=silent)).run()

    assert calls_of_episode_one(factory, "animate", "discard", "silent_render") == [
        "animate",
        "discard",
        "animate",
        "discard",
        "silent_render",
    ]


@pytest.mark.parametrize(
    ("missing", "invalid", "named"),
    [
        (("captions.json",), (), ["public/captions.json is missing"]),
        ((), ("shots.json",), ["public/shots.json is invalid"]),
        (
            ("captions.json",),
            ("shots.json",),
            ["public/captions.json is missing", "public/shots.json is invalid"],
        ),
    ],
)
def test_bad_cue_files_go_back_to_the_animator_before_a_render(
    factory: Factory,
    missing: tuple[str, ...],
    invalid: tuple[str, ...],
    named: list[str],
) -> None:
    roles = BadCues(factory.world)
    roles.missing, roles.invalid = missing, invalid
    factory.roles = roles
    stop_after_episode_one(factory)
    factory.approve_vision()
    factory.run()

    assert calls_of_episode_one(factory, "animate", "silent_render") == [
        "animate",
        "animate",
        "silent_render",
    ]
    _, second = feedback_to_the_animator(factory)
    for problem in named:
        assert problem in second
    assert factory.world.count("final_check") == 1  # the episode went on


@pytest.mark.parametrize(
    ("call", "failure", "told"),
    [
        ("silent_render", RenderResult(False, "the kit broke"), "the kit broke"),
        ("silent_check", False, "The automatic checks failed"),
    ],
)
def test_a_failed_silent_render_or_check_reaches_the_animator(
    factory: Factory, call: str, failure: Any, told: str
) -> None:
    factory.world.answers[call] = [failure]
    stop_after_episode_one(factory)
    factory.approve_vision()
    factory.run()

    first, second = feedback_to_the_animator(factory)
    assert first == "" and told in second
    assert factory.world.count("final_check") == 1


# A kit that draws a test pattern with ffmpeg, with a tone only in a final render.
KIT = """
import subprocess, sys
episode, name, mode = sys.argv[1:4]
sound = [] if mode == "silent" else ["-f", "lavfi", "-i", "sine=d=3", "-c:a", "aac"]
subprocess.run(
    ["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi"]
    + ["-i", "testsrc2=s=1080x1920:r=30:d=3", *sound]
    + ["-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p"]
    + [f"{episode}/out/{name}.mp4"],
    check=True,
)
"""


class RecordedVoice(FakeVoice):
    """Writes the voice files the checks read."""

    def buy(self, paths: EpisodePaths, take: int, rebuy: Any) -> None:
        super().buy(paths, take, rebuy)
        paths.public.mkdir(parents=True, exist_ok=True)
        track = paths.public / "voice.mp3"
        subprocess_ffmpeg("-f", "lavfi", "-i", "sine=d=3", str(track))
        words = [
            {"word": "Hello.", "start": 0.2, "end": 2.5, "line": 1, "speaker": "a"}
        ]
        (paths.public / "words.json").write_text(json.dumps(words), "utf-8")


def subprocess_ffmpeg(*arguments: str) -> None:
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", *arguments], check=True)


def tiny_kit(data_dir: Path) -> None:
    folder = data_dir / "designs" / "v6"
    (folder / "kit").mkdir(parents=True)
    (folder / "DESIGN.md").write_text("A test pattern.", encoding="utf-8")
    (folder / "kit" / "render.py").write_text(KIT, encoding="utf-8")
    script = "{design}/kit/render.py"
    command = [sys.executable, script, "{episode}", "{name}", "{mode}"]
    (folder / "render.json").write_text(json.dumps({"command": command}))


def test_a_tiny_kit_renders_silently_and_passes_the_silent_check(
    factory: Factory,
) -> None:
    tiny_kit(factory.data_dir)
    factory.voice = RecordedVoice(factory.world)
    # The fake final render would replace the video that is looked at here.
    factory.world.answers["post"] = [StepFailed("enough")]
    silent = Filming(
        CommandRenderer(RenderMode.SILENT),
        ReportingVideoChecker(check_silent_video),
    )
    services = factory.pipeline_services(
        silent=silent, designs=DesignFolders(factory.data_dir)
    )
    factory.approve_vision()
    factory.pipeline(services=services).run()

    paths = EpisodePaths(factory.data_dir, "fox", "ep-01")
    assert probe(find_tools(), "mov", paths.video).audio is None
    report = json.loads((paths.check_folder / "report.json").read_bytes())
    assert report["passed"] is True
    assert factory.world.count("post") == 1  # the animation step was done
    assert factory.world.count("animate") == 1

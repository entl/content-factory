"""A data folder and fake agents, voice and checks for `measure-episode` runs.

Every fake reports what it does to a `World`, which keeps the order and can
interrupt at any of those events.
"""

import io
import json
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest
from test_voice import Fake as ElevenLabs

from content_factory import cli, elevenlabs, voice
from content_factory.agent_run import RECORDS_FILE, Outcome, Success
from content_factory.production.console import Console
from content_factory.production.episode import serial_slug
from content_factory.production.keyboard import TerminalKeyboard

IDEA = "A lighthouse keeper who is afraid of the dark"
SPOKEN = ["The lamp went out.", "Nobody came."]
LINES = {
    "voices": {"Narrator": "fakeVoice"},
    "rows": [
        {"type": "MUSIC", "text": "low drone"},
        {"type": "VO", "speaker": "Narrator", "text": SPOKEN[0]},
        {"type": "SFX", "text": "waves"},
        {"type": "VO", "speaker": "Narrator", "text": SPOKEN[1]},
    ],
}
SOUNDS = [
    {"row": 0, "file": "public/sfx/a.wav", "source": "code"},
    {"row": 2, "file": "public/sfx/b.wav", "source": "library"},
]
MODEL_USAGE = {
    "fake-large": {
        "inputTokens": 10,
        "outputTokens": 20,
        "cacheReadInputTokens": 30,
        "cacheCreationInputTokens": 40,
    }
}
RENDER = """
import sys
from pathlib import Path

design, episode, name = map(Path, sys.argv[1:4])
mode = design / "mode"
mode = mode.read_text() if mode.exists() else "good"
output = episode / "out" / f"{name}.mp4"
output.write_bytes(b"video")
with (design / "renders").open("a") as file:
    file.write(f"{name}\\n")
if mode == "fail":
    print("the kit broke")
    sys.exit(3)
"""


@dataclass
class World:
    data_dir: Path
    elevenlabs: ElevenLabs
    events: list[str] = field(default_factory=list)
    interrupt_at: tuple[str, int] | None = None  # an event and which time
    # What the director and the checks answer, used up in order; then success.
    reviews: list[str] = field(default_factory=list)
    finals: list[str] = field(default_factory=list)
    checks: list[bool] = field(default_factory=list)
    visions: list[str] = field(default_factory=list)
    # Returned instead of running the role, once, by the event's name.
    broken: dict[str, Any] = field(default_factory=dict)
    lines: dict[str, Any] = field(default_factory=lambda: LINES)
    sounds: list[dict[str, Any]] = field(default_factory=lambda: SOUNDS)
    skipped: set[str] = field(default_factory=set)  # files the roles do not write
    tasks: list[str] = field(default_factory=list)
    interactive: bool = True  # whether standard input is a terminal
    typed_ahead: str = ""  # typed before the question appears

    @property
    def serial(self) -> Path:
        return self.data_dir / "serials" / serial_slug(IDEA)

    @property
    def episode(self) -> Path:
        return self.serial / "episodes" / "ep-01"

    @property
    def design(self) -> Path:
        return self.data_dir / "designs" / "v6"

    def event(self, name: str) -> None:
        self.events.append(name)
        if self.interrupt_at == (name, self.events.count(name)):
            self.interrupt_at = None
            raise KeyboardInterrupt

    def state(self) -> dict[str, Any]:
        return self._json(self.episode / "run" / "state.json")

    def report(self) -> dict[str, Any]:
        return self._json(self.episode / "run" / "report.json")

    def _json(self, path: Path) -> dict[str, Any]:
        document: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
        return document

    # The agents

    def run_role(self, **request: Any) -> Outcome:
        role, task = request["role"], request["task"]
        decisions = request["result_schema"]["properties"].get("decision", {})
        step = {
            "script-writer": "script",
            "sound-producer": "sfx",
            "animator": "animation",
            "post-producer": "post",
        }.get(role) or {
            "done": "vision",
            "approve": "script_review" if len(decisions["enum"]) == 2 else "final",
        }[decisions["enum"][0]]
        assert request["working_folder"] == self.serial
        assert request["reads_web"] is False
        assert request["instructions"].startswith("# ")
        self.tasks.append(task)
        self._record(request)
        self.event(step)
        if step in self.broken:
            outcome: Outcome = self.broken.pop(step)
            return outcome
        act: Callable[[], Any] = getattr(self, f"_{step}")
        return Success(act())

    def _record(self, request: dict[str, Any]) -> None:
        record = {
            "started_at": "2026-12-28T00:00:00+00:00",
            "run": request["run"],
            "role": request["role"],
            "attempt": 1,
            "model": request["model"],
            "duration_seconds": 1.5,
            "usage": {},
            "model_usage": MODEL_USAGE,
            "outcome": "success",
        }
        with (self.data_dir / RECORDS_FILE).open("a", encoding="utf-8") as file:
            file.write(json.dumps(record) + "\n")

    def _write(self, path: Path, text: str) -> None:
        if path.name not in self.skipped:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")

    def _vision(self) -> dict[str, str]:
        decision = self.visions.pop(0) if self.visions else "done"
        self._write(self.serial / "vision.md", "vision")
        return {"decision": decision, "reason": f"vision: {decision}"}

    def _script(self) -> dict[str, str]:
        self._write(self.episode / "script.md", "script")
        self._write(self.episode / "lines.json", json.dumps(self.lines))
        return {"summary": "written"}

    def _script_review(self) -> dict[str, str]:
        decision = self.reviews.pop(0) if self.reviews else "approve"
        return {"decision": decision, "feedback": f"review says {decision}"}

    def _sfx(self) -> dict[str, Any]:
        for name in ("a.wav", "b.wav"):
            self._write(self.episode / "public" / "sfx" / name, "sound")
        return {"sounds": self.sounds}

    def _animation(self) -> dict[str, str]:
        return {"summary": "animated"}

    def _post(self) -> dict[str, str]:
        self._write(self.episode / "post.md", "post")
        return {"summary": "posted"}

    def _final(self) -> dict[str, str]:
        decision = self.finals.pop(0) if self.finals else "approve"
        return {"decision": decision, "notes": f"director says {decision}"}

    # The checks

    def check_video(self, episode: Path) -> bool:
        self.event("check")
        assert (episode / "out" / "episode.mp4").read_bytes() == b"video"
        passed = self.checks.pop(0) if self.checks else True
        check = {
            "id": "loudness",
            "status": "pass" if passed else "fail",
            "measured": -14.0 if passed else -30.0,
            "message": "" if passed else "Too quiet.",
        }
        report = episode / "out" / "check" / "report.json"
        report.parent.mkdir(parents=True, exist_ok=True)
        report.write_text(json.dumps({"checks": [check]}), encoding="utf-8")
        return passed


class TypedInput(TerminalKeyboard):
    """Standard input as if from a terminal; lines are still read the real way."""

    def __init__(self, world: World) -> None:
        self._world = world

    def is_interactive(self) -> bool:
        return self._world.interactive

    def discard_pending(self) -> None:
        if not sys.stdin.closed:  # one test hands the question a closed stream
            sys.stdin.read(len(self._world.typed_ahead))


class Run:
    """One invocation at a time of `measure-episode` on a world."""

    def __init__(self, world: World, monkeypatch: pytest.MonkeyPatch) -> None:
        self.world = world
        self._monkeypatch = monkeypatch

    def __call__(self, answer: str = "yes\n") -> int:
        typed = io.StringIO(self.world.typed_ahead + answer)
        self._monkeypatch.setattr(sys, "stdin", typed)
        return cli.main(["measure-episode", IDEA])

    def renders(self) -> list[str]:
        log = self.world.design / "renders"
        return log.read_text().split() if log.exists() else []


def make_world(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, kit_folder: str = "kit"
) -> World:
    data_dir = tmp_path / "data folder"  # a space, as a Windows path may have
    monkeypatch.setenv("DATA_DIR", str(data_dir))
    monkeypatch.setenv("ELEVENLABS_API_KEY", "fake-key")
    monkeypatch.setenv("ELEVENLABS_MONTHLY_CREDITS", "1000")
    monkeypatch.setenv("VOICE_MAX_CREDITS_PER_TAKE", "500")
    assert cli.main(["init"]) == 0

    design = data_dir / "designs" / "v6"
    (design / kit_folder).mkdir(parents=True)
    (design / "DESIGN.md").write_text("design", encoding="utf-8")
    (design / kit_folder / "render.py").write_text(RENDER, encoding="utf-8")
    script = f"{{design}}/{kit_folder}/render.py"
    command = [sys.executable, script, "{design}", "{episode}", "{name}"]
    (design / "render.json").write_text(json.dumps({"command": command}))
    (data_dir / "policy" / "content.md").write_text("policy", encoding="utf-8")

    stand_in = ElevenLabs()
    world = World(data_dir, stand_in)
    monkeypatch.setattr(elevenlabs, "HTTPSConnection", stand_in)
    monkeypatch.setattr(cli, "run_role", world.run_role)
    monkeypatch.setattr(cli, "check_video", world.check_video)
    monkeypatch.setattr(cli, "TerminalKeyboard", lambda: TypedInput(world))

    write_outputs = voice._write

    def write(folder: Path, files: dict[str, bytes]) -> None:
        world.event("voice_outputs")
        write_outputs(folder, files)

    confirm = Console.confirm

    def ask(console: Console, question: str) -> bool:
        world.event("question")
        return confirm(console, question)

    monkeypatch.setattr(voice, "_write", write)
    monkeypatch.setattr(Console, "confirm", ask)
    return world

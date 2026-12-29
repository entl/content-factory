"""The render turn of a `DATA_DIR`, the progress file and the render mode."""

import json
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest
from production_fakes import Run, World, make_world
from test_agent_run import alive

from content_factory import process_tree
from content_factory.locking import file_lock
from content_factory.production import render_progress
from content_factory.production.episode import Design, EpisodePaths
from content_factory.production.exclusive import RENDER_LOCK, ExclusiveRenderer
from content_factory.production.ports import RenderNotStarted, RenderResult
from content_factory.production.render_command import CommandRenderer, RenderMode

# Writes its video, says so, and waits for the test as long as it is told to.
SCRIPT = """
import os, subprocess, sys, time
from pathlib import Path
episode, name, behaviour = sys.argv[1:4]
folder = Path(episode)
(folder / "arguments").write_text(" ".join(sys.argv[1:]))
(folder / "out" / f"{name}.mp4").write_bytes(b"video")
(folder / "started").write_text("")
print("the last words", flush=True)
if behaviour == "child":
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    (folder / "child.pid").write_text(str(child.pid))
    time.sleep(60)
if behaviour == "wait":
    while not (folder / "go").exists():
        time.sleep(0.02)
sys.exit(2 if behaviour == "fail" else 0)
"""

HOLDER = """
import sys
from pathlib import Path
from content_factory.locking import file_lock
with file_lock(Path(sys.argv[1])):
    print("held", flush=True)
    sys.stdin.readline()
"""


@pytest.fixture
def paths(tmp_path: Path) -> EpisodePaths:
    paths = EpisodePaths(tmp_path / "data folder", "a-serial", "ep-01")
    paths.episode.mkdir(parents=True)
    return paths


def design(paths: EpisodePaths, behaviour: str) -> Design:
    script = paths.data_dir / "render.py"
    script.write_text(SCRIPT)
    command = (sys.executable, str(script), "{episode}", "{name}", behaviour)
    return Design(paths.data_dir, command)


def renderer(limit: float = 60.0) -> ExclusiveRenderer:
    return ExclusiveRenderer(CommandRenderer(RenderMode.SILENT, limit))


def until(condition: Callable[[], bool]) -> None:
    deadline = time.monotonic() + 30
    while not condition():
        assert time.monotonic() < deadline, "waited too long"
        time.sleep(0.02)


def progress(paths: EpisodePaths) -> dict[str, Any]:
    """The file as it is now; empty while it is absent or being replaced."""
    try:
        content = paths.render_progress.read_bytes()
    except OSError:
        return {}
    result: dict[str, Any] = json.loads(content)
    return result


class Background:
    """One render on a thread of its own."""

    def __init__(
        self, paths: EpisodePaths, the_design: Design, name: str, limit: float = 60.0
    ) -> None:
        self.results: list[RenderResult] = []
        self.thread = threading.Thread(
            target=lambda: self.results.append(
                renderer(limit).render(paths, the_design, name)
            )
        )
        self.thread.start()

    def result(self) -> RenderResult:
        self.thread.join(timeout=30)
        (result,) = self.results
        return result


@contextmanager
def held_by_another_process(paths: EpisodePaths) -> Iterator[None]:
    lock = paths.data_dir / RENDER_LOCK
    with subprocess.Popen(
        [sys.executable, "-c", HOLDER, str(lock)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    ) as holder:
        assert holder.stdin is not None and holder.stdout is not None
        assert holder.stdout.readline() == "held\n"
        try:
            yield
        finally:
            holder.stdin.close()


def test_a_render_waits_for_another_process(paths: EpisodePaths) -> None:
    limit = 4.0
    with held_by_another_process(paths):
        render = Background(paths, design(paths, "good"), "one", limit)
        until(lambda: progress(paths).get("state") == "waiting")
        time.sleep(limit + 1)  # longer than the time limit
        assert not (paths.episode / "started").exists()
        waiting = progress(paths)
        assert waiting["output"] == "" and waiting["seconds"] >= limit

    assert render.result().succeeded


def test_two_renders_of_one_data_folder_never_overlap(paths: EpisodePaths) -> None:
    other = EpisodePaths(paths.data_dir, "a-serial", "ep-02")
    other.episode.mkdir(parents=True)
    the_design = design(paths, "wait")
    first = Background(paths, the_design, "one")
    until((paths.episode / "started").exists)
    second = Background(other, the_design, "two")
    until(lambda: progress(other).get("state") == "waiting")
    time.sleep(0.5)

    assert not (other.episode / "started").exists()
    (paths.episode / "go").write_text("")
    assert first.result().succeeded
    (other.episode / "go").write_text("")
    assert second.result().succeeded


def assert_turn_is_free(paths: EpisodePaths) -> None:
    with file_lock(paths.data_dir / RENDER_LOCK):
        pass
    assert not (paths.episode / "out" / "one.mp4").exists()


def test_a_failed_render_releases_the_turn(paths: EpisodePaths) -> None:
    result = renderer().render(paths, design(paths, "fail"), "one")

    assert not result.succeeded
    assert_turn_is_free(paths)
    assert progress(paths)["state"] == "failed"
    assert progress(paths)["output"].rstrip().endswith("the last words")


def test_a_timed_out_render_releases_the_turn_and_stops_its_children(
    paths: EpisodePaths,
) -> None:
    result = renderer(5.0).render(paths, design(paths, "child"), "one")

    assert not result.succeeded
    assert not alive(int((paths.episode / "child.pid").read_text()))
    assert_turn_is_free(paths)
    assert progress(paths)["state"] == "failed"


def test_an_interrupted_render_releases_the_turn(
    paths: EpisodePaths, monkeypatch: pytest.MonkeyPatch
) -> None:
    def interrupted(process: Any, deadline: float) -> int | None:
        until((paths.episode / "started").exists)
        raise KeyboardInterrupt

    monkeypatch.setattr(process_tree, "_wait", interrupted)
    threads = threading.active_count()
    with pytest.raises(KeyboardInterrupt):
        renderer().render(paths, design(paths, "wait"), "one")

    assert threading.active_count() == threads
    assert_turn_is_free(paths)
    assert progress(paths)["state"] == "failed"


def test_a_wait_can_be_interrupted(
    paths: EpisodePaths, monkeypatch: pytest.MonkeyPatch
) -> None:
    def interrupt(seconds: float) -> None:
        raise KeyboardInterrupt

    with held_by_another_process(paths):
        monkeypatch.setattr(time, "sleep", interrupt)
        with pytest.raises(KeyboardInterrupt):
            renderer().render(paths, design(paths, "good"), "one")
        monkeypatch.undo()

    assert progress(paths)["state"] == "failed"
    assert not (paths.episode / "started").exists()


def leave_an_old_log(paths: EpisodePaths) -> None:
    paths.run.mkdir(parents=True)
    paths.render_log("one").write_text("from an earlier attempt")


def test_an_interrupted_wait_shows_no_earlier_log(
    paths: EpisodePaths, monkeypatch: pytest.MonkeyPatch
) -> None:
    def interrupt(seconds: float) -> None:
        raise KeyboardInterrupt

    leave_an_old_log(paths)
    with held_by_another_process(paths):
        monkeypatch.setattr(time, "sleep", interrupt)
        with pytest.raises(KeyboardInterrupt):
            renderer().render(paths, design(paths, "good"), "one")
        monkeypatch.undo()

    assert progress(paths)["output"] == ""


def test_a_render_shows_no_earlier_log_before_it_writes_its_own(
    paths: EpisodePaths,
) -> None:
    seen: list[str] = []

    class LooksBeforeItWrites:
        def render(
            self, paths: EpisodePaths, design: Design, name: str
        ) -> RenderResult:
            seen.append(progress(paths)["output"])
            return RenderResult(True)

        def discard(self, paths: EpisodePaths, name: str) -> None:
            pass

    leave_an_old_log(paths)
    the_design = Design(paths.data_dir, ("render",))
    ExclusiveRenderer(LooksBeforeItWrites()).render(paths, the_design, "one")

    assert seen == [""]
    assert progress(paths)["output"] == ""


def test_the_progress_of_a_running_render(
    paths: EpisodePaths, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(render_progress, "REFRESH_SECONDS", 0.1)
    render = Background(paths, design(paths, "wait"), "one")

    def running() -> dict[str, Any]:
        seen = progress(paths)
        printed = "the last words" in seen.get("output", "")
        return seen if printed and seen["state"] == "running" else {}

    seen: dict[str, Any] = {}
    until(lambda: bool(seen.update(running()) or seen))
    until(lambda: running().get("seconds", 0) > seen["seconds"])
    (paths.episode / "go").write_text("")
    assert render.result().succeeded

    assert seen["render"] == "one"
    for field in ("started_at", "updated_at"):
        assert datetime.fromisoformat(seen[field]).utcoffset() is not None
    assert progress(paths)["state"] == "succeeded"


def test_a_render_that_cannot_start_ends_as_failed(paths: EpisodePaths) -> None:
    the_design = Design(paths.data_dir, ("no-such-program-anywhere",))

    with pytest.raises(RenderNotStarted):
        renderer().render(paths, the_design, "one")

    assert progress(paths)["state"] == "failed"
    assert_turn_is_free(paths)


def test_progress_that_cannot_be_written_stops_no_render(
    paths: EpisodePaths, monkeypatch: pytest.MonkeyPatch
) -> None:
    attempts: list[Path] = []

    def refuse(path: Path, content: bytes) -> None:
        attempts.append(path)
        raise PermissionError("a reader has it open")

    def unreadable(log: Path) -> str:
        raise PermissionError("held open")

    monkeypatch.setattr(render_progress, "write_atomically", refuse)
    monkeypatch.setattr(render_progress, "log_tail", unreadable)
    monkeypatch.setattr(render_progress, "REFRESH_SECONDS", 0.01)
    threads = threading.active_count()

    assert renderer().render(paths, design(paths, "good"), "one").succeeded

    assert attempts
    assert threading.active_count() == threads


@pytest.mark.parametrize("mode", list(RenderMode))
def test_the_mode_is_filled_in(paths: EpisodePaths, mode: RenderMode) -> None:
    the_design = design(paths, "{mode}")

    assert CommandRenderer(mode).render(paths, the_design, "one").succeeded

    seen = (paths.episode / "arguments").read_text()
    assert seen == f"{paths.episode} one {mode.value}"


def test_a_command_without_a_mode_gets_the_same_arguments(
    paths: EpisodePaths,
) -> None:
    renderer().render(paths, design(paths, "good"), "one")

    seen = (paths.episode / "arguments").read_text()
    assert seen == f"{paths.episode} one good"


@pytest.fixture
def world(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> World:
    return make_world(tmp_path, monkeypatch)


def test_measure_episode_waits_its_turn_and_renders_final(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    design_folder = world.data_dir / "designs" / "v6"
    script = design_folder / "kit" / "render.py"
    mode_file = design_folder / "rendered-mode"
    record = f"\nPath(r'{mode_file}').write_text(sys.argv[4])\n"
    script.write_text(script.read_text() + record)
    render_json = design_folder / "render.json"
    command = json.loads(render_json.read_bytes())["command"]
    render_json.write_text(json.dumps({"command": [*command, "{mode}"]}))
    paths = EpisodePaths(world.data_dir, world.serial.name, "ep-01")
    rendered_while_held: list[bool] = []
    held = threading.Event()

    def hold() -> None:
        with file_lock(world.data_dir / RENDER_LOCK):
            held.set()
            until(lambda: progress(paths).get("state") == "waiting")
            time.sleep(0.5)
            rendered_while_held.append(mode_file.exists())

    holder = threading.Thread(target=hold)
    holder.start()
    assert held.wait(timeout=10)

    assert Run(world, monkeypatch)() == 0

    holder.join(timeout=30)
    assert rendered_while_held == [False]
    assert mode_file.read_text() == "final"

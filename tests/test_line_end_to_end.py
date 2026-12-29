"""One idea becomes three drafts on the real wiring, over a kill of the worker.

The real roles, services, publisher, ledger, store, video checks and worker
process; see `line_worker.py` for what is faked. It takes a while: every role is
a process, and every render is checked with ffmpeg.
"""

import json
import os
import sys
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from functools import partial
from pathlib import Path

import pytest
from fake_postiz import FakePostiz, serving
from fake_telegram import World
from pipeline_fakes import Lines
from ready_line import POSTIZ_API_KEY, SETTINGS, ready_data_folder
from test_check_video import Clip, media, video  # noqa: F401 - fixtures
from test_serve import SECRET, served

from content_factory.api.child_process import ChildProcess
from content_factory.settings import Secret
from content_factory.storage.postgres import open_store

TESTS = Path(__file__).parent


def _design(data_dir: Path, clip: Path) -> None:
    folder = data_dir / "designs" / "v6"
    (folder / "kit").mkdir(parents=True)
    (folder / "DESIGN.md").write_text("A made-up design.", "utf-8")
    render = [sys.executable, str(TESTS / "line_render.py"), str(clip)]
    command = [*render, "{episode}", "{name}"]
    (folder / "render.json").write_text(json.dumps({"command": command}), "utf-8")


@contextmanager
def worker(folder: Path) -> Iterator[Callable[[Callable[[], bool]], None]]:
    """The worker's process, run as `serve` runs it; gives a wait on its work."""
    ended: list[bool] = []
    log = folder / "worker.log"

    def wait_until(done: Callable[[], bool]) -> None:
        give_up = time.monotonic() + 120
        while not done():
            assert not ended and time.monotonic() < give_up, log.read_text(
                errors="replace"
            )
            time.sleep(0.05)

    with (
        log.open("ab") as output,
        ChildProcess(
            [sys.executable, str(TESTS / "line_worker.py"), str(folder)],
            name="pipeline worker",
            cwd=folder,
            environment=os.environ,
            output=output,
            on_ended=partial(ended.append, True),
        ),
    ):
        yield wait_until


@pytest.fixture
def postiz(monkeypatch: pytest.MonkeyPatch) -> Iterator[FakePostiz]:
    with serving(monkeypatch) as fake:
        yield fake


@pytest.fixture
def line(
    database: Secret,
    world: World,
    postiz: FakePostiz,
    video: Clip,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> World:
    ready_data_folder(world.data_dir)
    _design(world.data_dir, video(seconds="1"))
    settings = SETTINGS | {
        "DATA_DIR": str(world.data_dir),
        "DATABASE_URL": database.get_secret_value(),
        "POSTIZ_URL": postiz.url,
        "POSTIZ_API_KEY": POSTIZ_API_KEY,
        "FREESOUND_API_KEY": "fs_fake-key",
        "API_OWNER_SECRET": SECRET,
        # The stand-in for Claude plays the pipeline's roles only.
        "TREND_ANALYSIS": "off",
    }
    for name, value in settings.items():
        monkeypatch.setenv(name, value)
    return world


def test_one_idea_becomes_three_drafts_over_a_restart(
    line: World, database: Secret, postiz: FakePostiz, tmp_path: Path
) -> None:
    open_database = partial(open_store, database)
    purchases = Lines(tmp_path / "elevenlabs.jsonl")

    def decisions_open() -> bool:
        with open_database() as store:
            return bool(store.decisions.list_open())

    def serials() -> list[str]:
        with open_database() as store:
            return [serial.status for serial in store.serials.list_all()]

    with served(tmp_path) as api:
        api.request("POST", "/api/inbox", {"text": "a fox"})
        assert api.interrupt() == 0, api.output()

    # Stays in the second episode's post-production: the first
    # draft is sent, two episodes are paid for and no purchase is under way.
    (tmp_path / "hang").write_text("post-producer ep-02")
    with worker(tmp_path) as wait_until:
        wait_until(decisions_open)
        line.run()
        (message,) = line.server.with_buttons
        line.server.tap(message, "Approve")
        line.run()
        wait_until((tmp_path / "hanging").exists)

    assert len(postiz.post_bodies()) == 1
    bought_before = len(purchases.read())
    assert bought_before == 4  # a voice take and a sound for two episodes
    assert serials() == ["production"]

    (tmp_path / "hang").unlink()
    with worker(tmp_path) as wait_until:
        wait_until(lambda: serials() == ["finished"])

    bodies = postiz.post_bodies()
    captions = [post["posts"][0]["value"][0]["content"] for post in bodies]
    assert captions == [f"A fox story, ep-0{number}." for number in (1, 2, 3)]
    assert len(postiz.received("POST /upload")) == 3
    requests = [(each["path"], each["text"]) for each in purchases.read()]
    assert len(requests) == len(set(requests)) == 6
    with open_database() as store:
        (serial,) = store.serials.list_all()
        episodes = store.episodes.list_for_serial(serial.id)
        assert [episode.status for episode in episodes] == ["draft_sent"] * 3
        # The vision approval was the only thing ever asked of the owner.
        only = store.decisions.get(1)
        assert only is not None
        assert (only.kind, only.answered_via) == ("approval", "telegram")
        assert only.subject.endswith(": vision")
        assert store.decisions.get(2) is None

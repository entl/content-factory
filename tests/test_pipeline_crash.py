"""A process that dies without cleanup, and the restart after it.

Each case runs the pipeline in a child process that ends itself at one point,
then runs it again in a second one. The cases share nothing but the Postgres
server, so they run several at a time.
"""

import os
import signal
import subprocess
import sys
import time
import uuid
from collections import Counter
from collections.abc import Iterator
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import psycopg
import pytest
from pipeline_child import EXITED
from pipeline_fakes import Factory, World
from postgres_server import TestDatabases

from content_factory.pipeline.pipeline import PipelineBusy
from content_factory.pipeline.ports import DraftState, DraftStatus
from content_factory.settings import Secret

# One worker takes the whole file, so that `cases` runs once.
pytestmark = pytest.mark.xdist_group("pipeline_crash")

CHILD = Path(__file__).with_name("pipeline_child.py")
AT_A_TIME = max(2, min(8, (os.cpu_count() or 2) // 2))

# By step: the points where its work starts, where the work is done and nothing
# is saved yet, and where the result is saved but not the graph's position. A
# start is left out where nothing tells it apart from the end of the same step.
POINTS = {
    "idea": ("before:idea", "written:idea", "saved:idea"),
    "safety_check": ("end:safety", "saved:safety_check"),
    "vision": ("end:vision", "saved:vision"),
    "script": ("end:review_script", "saved:script"),
    "voice": ("start:voice", "end:judge_take", "saved:voice"),
    "sfx": ("start:sfx", "end:sfx", "saved:sfx"),
    "animation": ("start:animate", "end:silent_check", "saved:animation"),
    "post_production": ("end:final_check", "saved:post_production"),
    "final_review": ("end:review_video", "saved:final_review"),
    "publishing": ("start:find_draft", "end:send_draft", "saved:publishing"),
}
# The call that does a step's work.
WORK = {
    "safety_check": "safety",
    "vision": "vision",
    "script": "write",
    "voice": "voice",
    "sfx": "sfx",
    "animation": "animate",
    "post_production": "post",
    "final_review": "review_video",
    "publishing": "send_draft",
}
# The kill of one of SFX and animation after the other is saved.
ONE_LEFT = ("start:animate", "start:sfx")


def child(database: Secret, folder: Path, *point: str) -> int:
    command = [sys.executable, str(CHILD), database.get_secret_value(), str(folder)]
    done = subprocess.run(
        [*command, *point], capture_output=True, text=True, timeout=300, check=False
    )
    if done.returncode not in (0, EXITED):
        raise AssertionError(done.stderr[-4000:])
    return done.returncode


def saved_steps(database: Secret) -> list[tuple[str, str]]:
    """The finished step runs as (step, episode folder name or "")."""
    with psycopg.connect(database.get_secret_value()) as connection:
        rows = connection.execute(
            "SELECT step, number FROM step_runs "
            "LEFT JOIN episodes ON episodes.id = step_runs.episode_id "
            "WHERE finished_at IS NOT NULL"
        ).fetchall()
    return [(step, f"ep-{number:02d}" if number else "") for step, number in rows]


@dataclass
class Restarted:
    factory: Factory
    saved: list[tuple[str, str]]  # before the restart
    calls: list[str]  # before the restart


def kill_and_restart(databases: TestDatabases, folder: Path, point: str) -> Restarted:
    database = databases.create_migrated(f"test_{uuid.uuid4().hex}")
    episode = ("ep-01",) if point in ONE_LEFT else ()
    assert child(database, folder, "exit", point, *episode) == EXITED, point
    factory = Factory(database, folder)
    saved, calls = saved_steps(database), factory.world.calls()
    assert child(database, folder) == 0
    return Restarted(factory, saved, calls)


@pytest.fixture(scope="module")
def cases(
    databases: TestDatabases, tmp_path_factory: pytest.TempPathFactory
) -> Iterator[dict[str, Future[Restarted]]]:
    with ThreadPoolExecutor(AT_A_TIME) as pool:
        running = {}
        for points in POINTS.values():
            for point in points:
                folder = tmp_path_factory.mktemp("killed")
                running[point] = pool.submit(kill_and_restart, databases, folder, point)
        yield running


def assert_ended_well(factory: Factory) -> None:
    assert factory.statuses() == ("started", "finished", ["draft_sent"] * 3)
    assert factory.publications() == 3
    world: World = factory.world
    world.assert_no_renders_overlapped()
    sent = [e["request"] for e in world.purchases.read() if e["state"] == "sent"]
    assert len(sent) == len(set(sent)) == 3
    drafts = [each["draft"] for each in world.drafts.read()]
    assert sorted(drafts) == [f"fox/ep-0{number}" for number in (1, 2, 3)]
    with factory.open_store() as store:
        assert store.decisions.list_open() == []
        first = store.decisions.get(1)
        assert first is not None and first.kind == "approval"
        assert store.decisions.get(2) is None


@pytest.mark.parametrize(
    "point", [point for points in POINTS.values() for point in points]
)
def test_a_kill_and_restart_ends_as_an_unbroken_run(
    cases: dict[str, Future[Restarted]], point: str
) -> None:
    case = cases[point].result()

    assert_ended_well(case.factory)
    before, after = Counter(case.calls), Counter(case.factory.world.calls())
    if point.startswith("saved:") and point != "saved:idea":
        assert case.saved, "nothing was saved before the kill"
    for step, episode in case.saved:
        if step in WORK:
            call = f"{WORK[step]}:{episode}" if episode else WORK[step]
            assert after[call] == before[call], f"{step} was made again"


@pytest.mark.parametrize(
    ("point", "finished", "unfinished"),
    [("start:animate", "sfx", "animate"), ("start:sfx", "animate", "sfx")],
)
def test_only_the_unfinished_one_of_sfx_and_animation_runs_again(
    cases: dict[str, Future[Restarted]], point: str, finished: str, unfinished: str
) -> None:
    case = cases[point].result()

    assert case.factory.world.count(f"{finished}") == 3
    calls = Counter(case.factory.world.calls())
    assert (calls[f"{finished}:ep-01"], calls[f"{unfinished}:ep-01"]) == (1, 2)


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    path = tmp_path / "killed"
    path.mkdir()
    return path


def test_a_kill_while_the_vision_approval_is_open_opens_no_second_one(
    database: Secret, folder: Path
) -> None:
    assert child(database, folder, "exit", "asked:") == EXITED
    factory = Factory(database, folder)

    assert factory.run() is None
    (question,) = factory.open_decisions()
    assert question.kind == "approval"

    factory.answer()  # while no pipeline runs
    assert factory.run() is None
    assert_ended_well(factory)


def test_a_kill_while_a_voice_request_is_out_asks_before_buying_again(
    database: Secret, folder: Path
) -> None:
    assert child(database, folder, "exit", "sent:voice", "ep-01") == EXITED
    factory = Factory(database, folder)

    assert factory.run() is None
    (question,) = factory.open_decisions()
    assert "may or may not have been paid for" in question.reason
    assert [e["state"] for e in factory.world.purchases.read()] == ["sent"]

    factory.answer()
    assert factory.run() is None
    assert factory.statuses()[1] == "finished"
    requests = [e["request"] for e in factory.world.purchases.read()]
    assert requests[:3] == ["fox/ep-01/1#1", "fox/ep-01/1#2", "fox/ep-01/1#2"]


@pytest.mark.parametrize(("answer", "sends"), [("approve", 0), ("request_changes", 1)])
def test_an_unknown_draft_after_a_kill_asks_and_sends_no_second_one(
    database: Secret, folder: Path, answer: str, sends: int
) -> None:
    assert child(database, folder, "exit", "end:send_draft") == EXITED
    factory = Factory(database, folder)
    factory.world.answers["find_draft"] = [DraftStatus(DraftState.UNKNOWN)]

    assert factory.run() is None
    (question,) = factory.open_decisions()
    assert "unknown whether the draft was sent" in question.reason
    assert factory.world.count("send_draft") == 1

    factory.answer(answer, "again" if answer == "request_changes" else "")  # type: ignore[arg-type]
    assert factory.run() is None
    assert factory.statuses() == ("started", "finished", ["draft_sent"] * 3)
    assert factory.world.calls("send_draft").count("send_draft:ep-01") == 1 + sends


def test_a_second_pipeline_is_refused_until_the_first_one_dies(
    database: Secret, folder: Path
) -> None:
    command = [sys.executable, str(CHILD), database.get_secret_value(), str(folder)]
    first = subprocess.Popen([*command, "hang", "start:safety"])
    try:
        deadline = time.monotonic() + 60
        while not (folder / "hanging").exists():
            assert first.poll() is None and time.monotonic() < deadline
            time.sleep(0.05)
        factory = Factory(database, folder)
        with pytest.raises(PipelineBusy, match="another process"):
            factory.run()
    finally:
        # The child's own process: on Windows the venv's python.exe only starts it.
        if (folder / "hanging").exists():
            os.kill(int((folder / "hanging").read_text()), signal.SIGTERM)
        else:
            first.kill()
        first.wait()

    assert factory.run() is None
    (question,) = factory.open_decisions()
    assert question.kind == "approval"

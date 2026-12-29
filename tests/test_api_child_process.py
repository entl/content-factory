"""Starting and stopping a child process of `serve`."""

import os
import sys
import threading
import time
from pathlib import Path

from test_agent_run import alive

from content_factory.api.child_process import ChildProcess
from content_factory.api.views import WorkerState

# A worker whose step runs a program the way the pipeline's steps do.
WORKER = """
import math, os, subprocess, sys, time
from pathlib import Path
from content_factory import process_tree

step = "import os,time;from pathlib import Path;" \\
    "Path('step.tmp').write_text(str(os.getpid()));" \\
    "os.replace('step.tmp','step.pid');time.sleep(120)"
Path("worker.pid").write_text(str(os.getpid()))
process_tree.run(
    [sys.executable, "-c", step], cwd=Path.cwd(), env=os.environ,
    stdin=subprocess.DEVNULL, stdout=sys.stdout.buffer, stderr=sys.stderr.buffer,
    deadline=math.inf,
)
"""


def wait_for(found: threading.Event | Path) -> None:
    give_up = time.monotonic() + 60
    while not (
        found.is_set() if isinstance(found, threading.Event) else found.exists()
    ):
        assert time.monotonic() < give_up
        time.sleep(0.02)


def test_leaving_stops_the_worker_and_what_it_started(tmp_path: Path) -> None:
    ended = threading.Event()
    with (
        (tmp_path / "output").open("wb") as output,
        ChildProcess(
            [sys.executable, "-c", WORKER],
            name="worker",
            cwd=tmp_path,
            environment=os.environ,
            output=output,
            on_ended=ended.set,
        ) as worker,
    ):
        wait_for(tmp_path / "step.pid")
        assert worker.state() is WorkerState.RUNNING
        started = time.monotonic()
    assert time.monotonic() - started < 10
    assert worker.state() is WorkerState.STOPPED
    assert not ended.is_set()
    for name in ("worker.pid", "step.pid"):
        assert not alive(int((tmp_path / name).read_text()))


def test_worker_that_ends_by_itself_is_reported(tmp_path: Path) -> None:
    ended = threading.Event()
    with (
        (tmp_path / "output").open("wb") as output,
        ChildProcess(
            [sys.executable, "-c", "pass"],
            name="worker",
            cwd=tmp_path,
            environment=os.environ,
            output=output,
            on_ended=ended.set,
        ) as worker,
    ):
        wait_for(ended)
        while worker.state() is WorkerState.RUNNING:
            time.sleep(0.02)
        assert worker.state() is WorkerState.STOPPED


def test_no_worker_to_run(tmp_path: Path) -> None:
    ended = threading.Event()
    with (
        (tmp_path / "output").open("wb") as output,
        ChildProcess(
            None,
            name="worker",
            cwd=tmp_path,
            environment=os.environ,
            output=output,
            on_ended=ended.set,
        ) as worker,
    ):
        assert worker.state() is WorkerState.NOT_CONNECTED
    assert not ended.is_set()

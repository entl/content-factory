"""The whole `serve` command, each in a process of its own."""

import json
import signal
import socket
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import psycopg
import pytest
from backup_fakes import write_files
from test_agent_run import alive
from test_storage import add_episode, add_serial

from content_factory.api.server import bind
from content_factory.cli import main
from content_factory.errors import ServeError
from content_factory.settings import Secret
from content_factory.storage.postgres import open_store
from content_factory.storage.records import NewPublication

TESTS = Path(__file__).parent
SECRET = "owner-secret-" + "x" * 32
# Sends Ctrl+C to the console of another process, as the keyboard would.
CTRL_C = """
import ctypes, sys
kernel32 = ctypes.WinDLL("kernel32")
kernel32.FreeConsole()
assert kernel32.AttachConsole(int(sys.argv[1]))
kernel32.SetConsoleCtrlHandler(None, True)
assert kernel32.GenerateConsoleCtrlEvent(0, 0)
"""


def free_port() -> int:
    with socket.socket() as found:
        found.bind(("127.0.0.1", 0))
        port: int = found.getsockname()[1]
        return port


def wait_until(done: Callable[[], bool], seconds: float = 60) -> None:
    give_up = time.monotonic() + seconds
    while not done():
        assert time.monotonic() < give_up
        time.sleep(0.05)


class Served:
    def __init__(self, process: subprocess.Popen[bytes], port: int, log: Path):
        self.process = process
        self.port = port
        self._log = log

    def output(self) -> str:
        return self._log.read_text(encoding="utf-8", errors="replace")

    def request(self, method: str, path: str, body: Any = None) -> Any:
        arguments = [] if body is None else [json.dumps(body), SECRET]
        done = subprocess.run(
            [sys.executable, str(TESTS / "serve_client.py"), "request"]
            + [str(self.port), method, path, *arguments],
            capture_output=True,
            text=True,
            check=False,
            timeout=60,
        )
        assert done.returncode == 0, done.stderr + self.output()
        return json.loads(done.stdout)["body"]

    def interrupt(self) -> int:
        """As Ctrl+C does; returns the exit code, which must come within 10 s."""
        if sys.platform == "win32":
            subprocess.run(
                [sys.executable, "-c", CTRL_C, str(self.process.pid)],
                check=True,
                timeout=30,
            )
        else:
            self.process.send_signal(signal.SIGINT)
        return self.process.wait(timeout=10)


def _own_console() -> dict[str, Any]:
    """So that Ctrl+C reaches the command and not the test run; no window shows."""
    if sys.platform != "win32":
        return {}
    hidden = subprocess.STARTUPINFO()
    hidden.dwFlags = subprocess.STARTF_USESHOWWINDOW
    hidden.wShowWindow = subprocess.SW_HIDE
    return {"creationflags": subprocess.CREATE_NEW_CONSOLE, "startupinfo": hidden}


@contextmanager
def served(folder: Path, *worker: str) -> Iterator[Served]:
    port = free_port()
    log = folder / f"serve-{port}.log"
    with log.open("wb") as output:
        process = subprocess.Popen(
            [sys.executable, str(TESTS / "serve_fake.py"), str(port), *worker],
            cwd=folder,
            stdin=subprocess.DEVNULL,
            stdout=output,
            stderr=output,
            **_own_console(),
        )
    running = Served(process, port, log)
    try:
        wait_until(lambda: "Ctrl+C" in running.output() or process.poll() is not None)
        assert process.poll() is None, running.output()
        yield running
    finally:
        process.kill()
        process.wait()


@pytest.fixture
def settings(database: Secret, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", database.get_secret_value())
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("API_OWNER_SECRET", SECRET)
    monkeypatch.setenv("PYTHONUNBUFFERED", "1")


@pytest.mark.usefixtures("settings")
def test_ctrl_c_stops_everything_and_a_restart_resumes(tmp_path: Path) -> None:
    worker = (str(TESTS / "fake_worker.py"), str(tmp_path))
    (tmp_path / "hang").touch()
    stream = tmp_path / "events"
    with served(tmp_path, *worker) as first:
        assert "The pipeline worker is running." in first.output()
        first.request("POST", "/api/inbox", {"text": "a fox"})
        wait_until((tmp_path / "step.pid").exists)
        listener = subprocess.Popen(
            [sys.executable, str(TESTS / "serve_client.py"), "listen"]
            + [str(first.port), str(stream)]
        )
        try:
            wait_until(lambda: stream.exists() and b"changed" in stream.read_bytes())
            pids = [
                int((tmp_path / name).read_text())
                for name in ("worker.pid", "step.pid")
            ]
            assert [alive(pid) for pid in pids] == [True, True]

            second = subprocess.run(
                [sys.executable, str(TESTS / "serve_fake.py"), str(first.port)],
                capture_output=True,
                text=True,
                check=False,
                timeout=60,
            )
            assert second.returncode == 1
            assert second.stderr.startswith(f"error: cannot use port {first.port}")

            assert first.interrupt() == 0, first.output()
            assert listener.wait(timeout=10) == 0
        finally:
            listener.kill()
    assert [alive(pid) for pid in pids] == [False, False]
    assert "Stopped." in first.output()
    assert "Traceback" not in first.output()
    assert "ERROR" not in first.output()
    assert SECRET not in first.output()

    (tmp_path / "hang").unlink()
    with served(tmp_path, *worker) as again:
        wait_until(lambda: bool(again.request("GET", "/api/decisions")))
        assert again.interrupt() == 0, again.output()


@pytest.mark.usefixtures("settings")
def test_as_shipped_no_step_runs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in ("ELEVENLABS_MONTHLY_CREDITS", "ELEVENLABS_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    with served(tmp_path) as shipped:
        assert "The worker is not running steps" in shipped.output()
        shipped.request("POST", "/api/inbox", {"text": "a fox"})
        assert shipped.request("GET", "/api/board")["worker"] == "not_connected"
        (idea,) = shipped.request("GET", "/api/inbox")
        assert idea["text"] == "a fox"
        assert shipped.request("GET", "/api/usage")["elevenlabs"]["limit"] is None
        assert shipped.interrupt() == 0, shipped.output()
    assert "Traceback" not in shipped.output()


@pytest.mark.usefixtures("settings")
def test_worker_that_ends_and_no_secret(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("API_OWNER_SECRET")
    with served(tmp_path, "-c", "pass") as running:
        wait_until(lambda: "The pipeline worker ended." in running.output())
        assert "API_OWNER_SECRET is not set" in running.output()
        assert running.request("GET", "/api/board")["worker"] == "stopped"
        assert running.interrupt() == 0, running.output()


@pytest.mark.usefixtures("settings")
def test_usage_of_the_served_factory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Real processes, and a real wait for the plan."""
    monkeypatch.setenv("ELEVENLABS_MONTHLY_CREDITS", "1000")
    (tmp_path / "plan-limit").touch()
    with served(tmp_path, str(TESTS / "fake_worker.py"), str(tmp_path)) as running:

        def usage() -> Any:
            return running.request("GET", "/api/usage")

        running.request("POST", "/api/inbox", {"text": "a fox"})
        wait_until(lambda: bool(usage()["claude"]["waits"]))
        shown = usage()
        assert shown["claude"]["waits"][0]["step"] == "safety_check"
        assert shown["claude"]["records"]["totals"]["outcomes"] == {"plan_limit": 1}
        assert shown["disk"]["total_bytes"] > 0

        (tmp_path / "plan-limit").unlink()
        wait_until(lambda: bool(running.request("GET", "/api/decisions")))
        assert usage()["claude"]["waits"] == []
        (decision,) = running.request("GET", "/api/decisions")
        path = f"/api/decisions/{decision['id']}/answer"
        running.request("POST", path, {"answer": "approve"})
        wait_until(lambda: usage()["elevenlabs"]["used"] > 0)
        assert usage()["elevenlabs"]["limit"] == 1000
        assert usage()["claude"]["records"]["totals"]["outcomes"]["success"] >= 3
        assert running.interrupt() == 0, running.output()


def test_the_socket_is_on_loopback_only_and_not_shared() -> None:
    with bind(free_port()) as listener:
        host, port = listener.getsockname()
        assert host == "127.0.0.1"
        with pytest.raises(ServeError, match=f"cannot use port {port}"):
            bind(port)


def test_help_offers_no_host(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        main(["serve", "--help"])
    shown = capsys.readouterr().out
    assert "--port" in shown
    assert "--host" not in shown


@pytest.mark.parametrize(
    ("variables", "expected"),
    [
        ({}, "missing settings: DATA_DIR, DATABASE_URL"),
        # Refused at once; Windows takes 2 s to give up on a closed port.
        ({"DATABASE_URL": "postgresql://a:b@127.0.0.1:port/c"}, "cannot connect"),
        ({"API_OWNER_SECRET": "short-secret"}, "API_OWNER_SECRET must be at least 32"),
    ],
)
def test_cannot_start(
    variables: dict[str, str],
    expected: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    if variables:
        monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
        monkeypatch.setenv("DATABASE_URL", "postgresql://a:b@127.0.0.1:1/c")
    for name, value in variables.items():
        monkeypatch.setenv(name, value)
    assert main(["serve"]) == 1
    error = capsys.readouterr().err
    assert error.startswith("error: ")
    assert expected in error
    assert "short-secret" not in error


def test_not_migrated(
    empty_database: Secret,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("DATABASE_URL", empty_database.get_secret_value())
    assert main(["serve"]) == 1
    assert "not migrated" in capsys.readouterr().err


@pytest.mark.usefixtures("settings")
def test_takes_a_backup_soon_after_start(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    backups = tmp_path / "backups"
    backups.mkdir()
    monkeypatch.setenv("BACKUP_DIR", str(backups))
    with served(tmp_path) as running:
        wait_until(lambda: bool(list(backups.glob("*.zip"))))
        assert running.interrupt() == 0, running.output()
    assert "Traceback" not in running.output()


@pytest.mark.usefixtures("settings")
def test_refused_backup_folder_stops_the_start(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("BACKUP_DIR", "relative")
    assert main(["serve", "--port", str(free_port())]) == 1
    assert "BACKUP_DIR must be an absolute path" in capsys.readouterr().err


@pytest.mark.usefixtures("settings")
def test_cleans_a_due_episode_soon_after_start(
    database: Secret, tmp_path: Path
) -> None:
    with open_store(database) as store:
        episode = add_episode(store, add_serial(store, "fox"))
        publication = store.publications.record_draft(
            NewPublication(episode_id=episode.id, platform="tiktok")
        )
        store.publications.confirm_published(publication.id)
        store.episodes.change_status(episode.id, "published")
    with psycopg.connect(database.get_secret_value()) as connection:
        connection.execute(
            "UPDATE publications SET published_at = now() - interval '8 days'"
        )
    folder = tmp_path / "data" / "serials" / "fox" / "episodes" / "ep-01"
    write_files(folder, {"out/episode.mp4": b"video", "out/silent-1.mp4": b"left"})
    record = tmp_path / "data" / "cleanup.jsonl"

    def finished() -> bool:
        return record.exists() and b'"finished"' in record.read_bytes()

    with served(tmp_path) as running:
        wait_until(finished)
        assert running.interrupt() == 0, running.output()
    assert not (folder / "out" / "silent-1.mp4").exists()
    assert (folder / "out" / "episode.mp4").read_bytes() == b"video"
    assert "Traceback" not in running.output()

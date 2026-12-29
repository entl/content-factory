"""What `serve` refuses to start on. Nothing gets as far as a port."""

import json
import subprocess
import threading
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest
from fake_postiz import FakePostiz, serving
from fake_telegram import TOKEN, FakeTelegram
from fakes import Fake
from ready_line import POSTIZ_API_KEY, SETTINGS, ready_data_folder

from content_factory import agent_run, startup_check
from content_factory.api import command
from content_factory.cli import main
from content_factory.settings import Secret

LIMITS = (
    "ELEVENLABS_MONTHLY_CREDITS",
    "VOICE_MAX_CREDITS_PER_TAKE",
    "SFX_MAX_CREDITS_PER_EPISODE",
)
# Taken before a test replaces it.
WORKER_COMMAND = command.WORKER_COMMAND


@dataclass
class Line:
    """All a passing check needs, for a test to break."""

    data_dir: Path
    claude: Fake
    telegram: FakeTelegram
    postiz: FakePostiz
    started: Path  # made by either child
    env: pytest.MonkeyPatch

    def refused(self, capsys: pytest.CaptureFixture[str]) -> str:
        assert main(["serve"]) == 1
        captured = capsys.readouterr()
        assert captured.out == ""
        assert not self.started.exists()
        assert all(line.startswith("error: ") for line in captured.err.splitlines())
        return captured.err


@pytest.fixture
def line(
    database: Secret,
    telegram: FakeTelegram,
    fake: Fake,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[Line]:
    data_dir = ready_data_folder(tmp_path / "DISTINCTIVE-data")
    started = tmp_path / "started"
    child = ("touch", str(started))
    monkeypatch.setattr(command, "WORKER_COMMAND", child)
    monkeypatch.setattr(command, "BOT_COMMAND", child)
    monkeypatch.setattr(agent_run, "CLAUDE", fake.program)
    with serving(monkeypatch) as postiz:
        values = SETTINGS | {
            "DATA_DIR": str(data_dir),
            "DATABASE_URL": database.get_secret_value(),
            "POSTIZ_URL": postiz.url,
            "POSTIZ_API_KEY": POSTIZ_API_KEY,
        }
        for name, value in values.items():
            monkeypatch.setenv(name, value)
        yield Line(data_dir, fake, telegram, postiz, started, monkeypatch)


def test_everything_missing_or_unreachable_is_named_at_once(
    line: Line, capsys: pytest.CaptureFixture[str]
) -> None:
    for name in ("ELEVENLABS_API_KEY", "TELEGRAM_OWNER_ID", "POSTIZ_API_KEY"):
        line.env.delenv(name)
    line.env.setenv("PUBLISH_HOUR", "25")
    line.telegram.offline = True
    (line.data_dir / "voices.json").unlink()

    error = line.refused(capsys)

    for named in (
        "ELEVENLABS_API_KEY",
        "TELEGRAM_OWNER_ID",
        "POSTIZ_API_KEY",
        "PUBLISH_HOUR",
        "Telegram: getMe",
        "voice list",
    ):
        assert named in error
    # Postiz was not asked without its key, so it is not reported again.
    assert not line.postiz.requests
    assert len(error.splitlines()) == 6


@pytest.mark.parametrize("value", [None, "many"], ids=["missing", "invalid"])
@pytest.mark.parametrize("name", LIMITS)
def test_no_start_without_each_credit_limit(
    line: Line, name: str, value: str | None, capsys: pytest.CaptureFixture[str]
) -> None:
    if value is None:
        line.env.delenv(name)
    else:
        line.env.setenv(name, value)

    (error,) = line.refused(capsys).splitlines()

    assert name in error


def _no_data_folder(line: Line) -> None:
    line.env.setenv("DATA_DIR", str(line.data_dir / "gone"))


def _read_only_data_folder(line: Line) -> None:
    def refuse(path: Path, content: bytes) -> Path:
        raise PermissionError(13, "Permission denied")

    line.env.setattr(startup_check, "write_temporary", refuse)


def _unreachable_database(line: Line) -> None:
    # Refused at once; Windows takes 2 s to give up on a closed port.
    line.env.setenv("DATABASE_URL", "postgresql://a:b@127.0.0.1:port/c")


def _signed_out(line: Line) -> None:
    line.claude.set(auth=json.dumps({"loggedIn": False, "authMethod": "none"}))


def _two_channels(line: Line) -> None:
    line.postiz.channels.append(dict(line.postiz.channels[0], id="channel-2"))


BROKEN: dict[str, tuple[Callable[[Line], object], str]] = {
    "database": (_unreachable_database, "DATABASE_URL: cannot connect"),
    "data folder": (_no_data_folder, "DATA_DIR: the data folder does not exist"),
    "read-only data folder": (
        _read_only_data_folder,
        "DATA_DIR: the data folder cannot be written to",
    ),
    "backup folder": (
        lambda line: line.env.setenv("BACKUP_DIR", "relative"),
        "BACKUP_DIR must be an absolute path",
    ),
    "content policy": (
        lambda line: (line.data_dir / "policy" / "content.md").unlink(),
        "content policy: DATA_DIR/policy/content.md is missing",
    ),
    "voice list": (
        lambda line: (line.data_dir / "voices.json").write_text("[]", "utf-8"),
        "voice list: DATA_DIR",
    ),
    "claude": (_signed_out, "Claude Code: Claude Code is not signed in"),
    "ffmpeg": (lambda line: line.env.setenv("PATH", ""), "ffmpeg is not on PATH"),
    "telegram": (
        lambda line: setattr(line.telegram, "offline", True),
        "Telegram: getMe",
    ),
    "postiz": (_two_channels, "Postiz: Postiz must have one enabled TikTok channel"),
}


@pytest.mark.parametrize("broken", BROKEN)
def test_each_failing_check_names_what_failed(
    line: Line, broken: str, capsys: pytest.CaptureFixture[str]
) -> None:
    break_it, expected = BROKEN[broken]
    break_it(line)

    # One line: what depends on the failed check is not reported as well.
    (error,) = line.refused(capsys).splitlines()

    assert error.startswith(f"error: {expected}")


def test_a_service_that_does_not_answer_is_given_up_on(
    line: Line, capsys: pytest.CaptureFixture[str]
) -> None:
    release = threading.Event()

    def hang(method: str) -> None:
        release.wait(60)

    line.telegram.on_request = hang
    # Not the fake `claude`, which a limit this short could cut off.
    line.env.setattr(startup_check, "sign_in_problem", lambda time_limit: None)
    line.env.setattr(startup_check, "CHECK_SECONDS", 1.0)

    try:
        error = line.refused(capsys)
    finally:
        release.set()

    assert "error: Telegram did not answer within 1 seconds" in error


def test_no_message_holds_a_value(
    line: Line, capsys: pytest.CaptureFixture[str]
) -> None:
    secrets = {
        "DATABASE_URL": "postgresql://who:DISTINCTIVE-pw@127.0.0.1:port/c",
        "ELEVENLABS_API_KEY": "sk_DISTINCTIVE key",
        "VOICE_MAX_CREDITS_PER_TAKE": "DISTINCTIVE-limit",
        "TELEGRAM_OWNER_ID": "DISTINCTIVE-owner",
        "POSTIZ_URL": "http://who:DISTINCTIVE-url@127.0.0.1:1",
        "API_OWNER_SECRET": "DISTINCTIVE-short",
    }
    for name, value in secrets.items():
        line.env.setenv(name, value)
    line.telegram.offline = True  # its own error holds the token's address
    (line.data_dir / "voices.json").write_text("{", "utf-8")

    error = line.refused(capsys)

    assert len(error.splitlines()) >= 8
    assert "DISTINCTIVE" not in error
    assert TOKEN not in error


def test_the_worker_alone_refuses_without_the_limits(line: Line) -> None:
    for name in LIMITS:
        line.env.delenv(name)

    # The command `serve` runs, started directly.
    done = subprocess.run(
        WORKER_COMMAND, capture_output=True, text=True, check=False, timeout=60
    )

    assert done.returncode == 1
    assert done.stderr.startswith("error: missing settings")
    assert all(name in done.stderr for name in LIMITS)

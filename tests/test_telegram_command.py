"""`content-factory telegram-bot`: what it needs and how it ends."""

from pathlib import Path

import pytest
from fake_telegram import OWNER, TOKEN, Failure, FakeTelegram
from postgres_server import TestDatabases

from content_factory.cli import main
from content_factory.locking import file_lock
from content_factory.settings import Secret


@pytest.fixture
def settings(database: Secret, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    data_dir = tmp_path / "data"
    monkeypatch.setenv("DATA_DIR", str(data_dir))
    monkeypatch.setenv("DATABASE_URL", database.get_secret_value())
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", TOKEN)
    monkeypatch.setenv("TELEGRAM_OWNER_ID", str(OWNER))
    return data_dir


def the_error(capsys: pytest.CaptureFixture[str]) -> str:
    output = capsys.readouterr()
    assert "DISTINCTIVE" not in output.out + output.err
    [line] = output.err.splitlines()
    assert line.startswith("error: ")
    return line


@pytest.mark.parametrize("token", [None, "", "  "])
def test_without_a_token_the_bot_is_off(
    token: str | None,
    telegram: FakeTelegram,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    if token is not None:
        monkeypatch.setenv("TELEGRAM_BOT_TOKEN", token)

    assert main(["telegram-bot"]) == 0

    output = capsys.readouterr()
    assert output.out == "Telegram bot is off: TELEGRAM_BOT_TOKEN is not set.\n"
    assert output.err == ""
    assert telegram.requests == []


@pytest.mark.parametrize(
    "name, value",
    [
        ("TELEGRAM_OWNER_ID", ""),
        ("TELEGRAM_OWNER_ID", "@owner"),
        ("TELEGRAM_OWNER_ID", "0"),
        ("TELEGRAM_OWNER_ID", "-5"),
        ("TELEGRAM_BOT_TOKEN", "DISTINCTIVE"),
        ("TELEGRAM_BOT_TOKEN", "12:DISTINCTIVE token"),
        ("TELEGRAM_BOT_TOKEN", "12:DISTINCTIVE/../x"),
        # Refused at once; Windows takes 2 s to give up on a closed port.
        ("DATABASE_URL", "postgresql://nobody@127.0.0.1:port/none"),
    ],
)
def test_bad_settings_stop_it_before_any_request(
    name: str,
    value: str,
    settings: Path,
    telegram: FakeTelegram,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv(name, value)

    assert main(["telegram-bot"]) == 1

    the_error(capsys)
    assert telegram.requests == []


def test_a_database_that_is_not_migrated_stops_it(
    settings: Path,
    databases: TestDatabases,
    telegram: FakeTelegram,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Not `empty_database`: that is the one `settings` has migrated.
    empty = databases.create("not_migrated")
    monkeypatch.setenv("DATABASE_URL", empty.get_secret_value())

    assert main(["telegram-bot"]) == 1

    assert "not migrated" in the_error(capsys)
    assert telegram.requests == []


def test_a_second_bot_is_refused(
    settings: Path, telegram: FakeTelegram, capsys: pytest.CaptureFixture[str]
) -> None:
    settings.mkdir()
    with file_lock(settings / "telegram-bot.lock"):
        assert main(["telegram-bot"]) == 1

    assert "another Telegram bot" in the_error(capsys)
    assert telegram.requests == []


def test_ctrl_c_ends_it_without_a_traceback(
    settings: Path, telegram: FakeTelegram, capsys: pytest.CaptureFixture[str]
) -> None:
    telegram.always["getUpdates"] = Failure(error=KeyboardInterrupt())

    assert main(["telegram-bot"]) == 0

    output = capsys.readouterr()
    assert output.out == (
        "The Telegram bot is running. Press Ctrl+C to stop it.\n"
        "The Telegram bot stopped.\n"
    )
    assert output.err == ""


def test_a_refused_token_ends_it_with_an_error(
    settings: Path, telegram: FakeTelegram, capsys: pytest.CaptureFixture[str]
) -> None:
    telegram.always["getUpdates"] = Failure(status=401)

    assert main(["telegram-bot"]) == 1

    output = capsys.readouterr()
    assert "error: Telegram refused TELEGRAM_BOT_TOKEN" in output.err
    assert "DISTINCTIVE" not in output.out + output.err

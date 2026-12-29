"""`content-factory backup`: what it holds, and what keeps it whole."""

import sys
import zipfile
from pathlib import Path

import pytest
from backup_fakes import (
    INCLUDED,
    LEDGER,
    ROWS,
    Clock,
    NoDatabase,
    made_data_folder,
    run_sql,
    write_files,
)
from fake_telegram import OWNER, TOKEN, FakeTelegram
from test_data_dir_location import checkout_at, link_folder

from content_factory.backup import backup_folder
from content_factory.backup.archive import Damaged
from content_factory.backup.backup_folder import BackupFolder
from content_factory.backup.data_folder import DataFolder, Listing
from content_factory.backup.database import DatabaseState, TableSink
from content_factory.backup.take import BackupTaker
from content_factory.cli import main
from content_factory.locking import file_lock
from content_factory.settings import Secret
from content_factory.storage.database_copy import PostgresDatabase

CLOCK = Clock()  # one for all, so that no two backups have one name


@pytest.fixture
def data(tmp_path: Path) -> Path:
    return made_data_folder(tmp_path / "data")


@pytest.fixture
def backups(tmp_path: Path) -> Path:
    folder = tmp_path / "backups"
    folder.mkdir()
    return folder


@pytest.fixture
def settings(
    data: Path, backups: Path, database: Secret, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DATA_DIR", str(data))
    monkeypatch.setenv("BACKUP_DIR", str(backups))
    monkeypatch.setenv("DATABASE_URL", database.get_secret_value())


def taker(data: Path, backups: Path, database: object = None) -> BackupTaker:
    return BackupTaker(
        BackupFolder(backups),
        DataFolder(data, []),
        database or NoDatabase(),  # type: ignore[arg-type]
        CLOCK,
    )


def finals(backups: Path) -> list[Path]:
    return sorted(backups.glob("content-factory-backup-*.zip"))


def files_in(path: Path) -> dict[str, bytes]:
    with zipfile.ZipFile(path) as archive:
        return {
            name.removeprefix("files/"): archive.read(name)
            for name in archive.namelist()
            if name.startswith("files/")
        }


@pytest.mark.usefixtures("settings")
def test_holds_what_it_should_and_nothing_else(
    data: Path,
    backups: Path,
    database: Secret,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    write_files(tmp_path / "elsewhere", {"far.md": b"behind a link"})
    link_folder(data / "memory" / "linked", tmp_path / "elsewhere")
    run_sql(database, ROWS)

    assert main(["backup"]) == 0

    (path,) = finals(backups)
    assert files_in(path) == INCLUDED
    out = capsys.readouterr().out
    assert str(path) in out
    assert f"Size: {path.stat().st_size} bytes" in out
    assert "1 links" in out
    with zipfile.ZipFile(path) as archive:
        unpacked = b"".join(archive.read(name) for name in archive.namelist())
    assert database.get_secret_value().encode() not in unpacked
    if sys.platform != "win32":
        assert path.stat().st_mode & 0o077 == 0


def test_a_linked_top_folder_fails_the_backup(
    data: Path, backups: Path, tmp_path: Path
) -> None:
    (data / "memory").rename(tmp_path / "moved")
    link_folder(data / "memory", tmp_path / "moved")

    with pytest.raises(Exception, match="memory in DATA_DIR"):
        taker(data, backups).take()

    assert finals(backups) == []


def test_a_missing_data_folder_fails(tmp_path: Path, backups: Path) -> None:
    with pytest.raises(Exception, match="DATA_DIR does not exist"):
        taker(tmp_path / "gone", backups).take()
    assert finals(backups) == []


@pytest.mark.parametrize(
    "value",
    [
        "data",
        "data/inside",
        ".",
        "repo",
        "repo/inside",
        "main/inside",
        "data/../repo",
        "link",
        "relative",
    ],
)
def test_refused_backup_folder(
    value: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root = tmp_path / "main"
    git_dir = root / ".git" / "worktrees" / "job"
    git_dir.mkdir(parents=True)
    checkout_at(tmp_path / "repo", monkeypatch)
    (tmp_path / "repo" / ".git").write_text(f"gitdir: {git_dir.as_posix()}\n")
    link_folder(tmp_path / "link", tmp_path / "repo")
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("DATABASE_URL", "postgresql://a:b@127.0.0.1:1/c")
    path = value if value == "relative" else str(tmp_path / value)
    monkeypatch.setenv("BACKUP_DIR", path)

    assert main(["backup"]) == 1

    assert capsys.readouterr().err.startswith("error: BACKUP_DIR must be ")


@pytest.mark.usefixtures("settings")
def test_a_missing_backup_folder_is_not_created(
    backups: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    backups.rmdir()
    assert main(["backup"]) == 1
    assert "BACKUP_DIR does not exist" in capsys.readouterr().err
    assert not backups.exists()


@pytest.mark.parametrize("stage", ["copying", "reading back"])
def test_an_interrupted_backup_leaves_nothing(
    stage: str, data: Path, backups: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    taken = taker(data, backups).take()
    # As a crash would leave one.
    crashed = backups / ".content-factory-backup-20200101T000000000000Z.zip.partial"
    crashed.write_bytes(b"half")

    def fail(*args: object) -> None:
        raise OSError("made up") if stage == "copying" else Damaged("made up")

    with monkeypatch.context() as patched:
        if stage == "copying":
            patched.setattr(DataFolder, "read", fail)
        else:
            patched.setattr(backup_folder, "open_archive", fail)
        with pytest.raises(Exception, match="made up"):
            taker(data, backups).take()

    assert finals(backups) == [taken.backup.path]
    assert crashed.exists()
    assert [each.path for each in BackupFolder(backups).good_backups()] == [
        taken.backup.path
    ]

    taker(data, backups).take()

    assert not list(backups.glob("*.partial"))


def test_a_file_deleted_meanwhile_and_a_line_half_written(
    data: Path, backups: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (data / "voice" / "usage.jsonl").write_bytes(LEDGER + b'{"id": "half')
    listing = DataFolder.listing

    def then_delete(self: DataFolder) -> Listing:
        listed = listing(self)
        (data / "policy" / "content.md").unlink()
        return listed

    monkeypatch.setattr(DataFolder, "listing", then_delete)

    taken = taker(data, backups).take()

    held = files_in(taken.backup.path)
    assert "policy/content.md" not in held
    assert held["voice/usage.jsonl"] == LEDGER
    assert taken.left_out["files gone while copying"] == 1


def test_rows_committed_during_the_copy_are_left_out(
    data: Path, backups: Path, database: Secret
) -> None:
    class Busy(PostgresDatabase):
        def copy_out(self, sink: TableSink) -> DatabaseState:
            def writing(table: str):  # type: ignore[no-untyped-def]
                if table == "agent_runs":  # the first table; `usage` comes later
                    run_sql(
                        database,
                        "INSERT INTO usage (channel_id, provider, request_id, "
                        "requested_at, key, estimate) "
                        "VALUES ('c', 'p', 'late', now(), 'k', 1)",
                    )
                return sink(table)

            return super().copy_out(writing)

    taken = taker(data, backups, Busy(database)).take()

    with zipfile.ZipFile(taken.backup.path) as archive:
        assert archive.read("database/usage.copy") == b""


def test_a_database_that_was_never_migrated_is_refused(
    data: Path, backups: Path, empty_database: Secret
) -> None:
    with pytest.raises(Exception, match="not migrated"):
        taker(data, backups, PostgresDatabase(empty_database)).take()
    assert finals(backups) == []


@pytest.mark.usefixtures("settings")
def test_two_at_once(
    backups: Path,
    telegram: FakeTelegram,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", TOKEN)
    monkeypatch.setenv("TELEGRAM_OWNER_ID", str(OWNER))
    with file_lock(backups / ".content-factory-backup.lock"):
        assert main(["backup"]) == 1
    assert "already running" in capsys.readouterr().err
    assert telegram.requests == []


@pytest.mark.usefixtures("settings")
def test_a_failed_command_tells_the_owner(
    data: Path,
    backups: Path,
    telegram: FakeTelegram,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", TOKEN)
    monkeypatch.setenv("TELEGRAM_OWNER_ID", str(OWNER))
    backups.rmdir()

    assert main(["backup"]) == 1

    (sent,) = telegram.messages.values()
    assert sent.text == "Content factory: a backup failed. There is no good backup."
    assert (data / "backup-notice.json").exists()

    backups.mkdir()
    assert main(["backup"]) == 0
    assert not (data / "backup-notice.json").exists()

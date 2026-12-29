"""`content-factory restore`, and the round trip through `backup`."""

import json
import threading
import uuid
import zipfile
from collections.abc import Callable
from pathlib import Path

import psycopg
import pytest
from backup_fakes import (
    INCLUDED,
    ROWS,
    changed_byte,
    files_of,
    made_data_folder,
    rows_of,
    run_sql,
    write_files,
)
from postgres_server import TestDatabases

from content_factory.backup.data_folder import DataFolder
from content_factory.cli import main
from content_factory.files import write_atomically
from content_factory.locking import file_lock
from content_factory.settings import Secret
from content_factory.storage import migrator, postgres


class Factory:
    """A data folder and database with made-up content, and their backup."""

    def __init__(
        self,
        tmp_path: Path,
        source: Secret,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        self.data = made_data_folder(tmp_path / "data")
        self.backups = tmp_path / "backups"
        self.backups.mkdir()
        self.database = source
        self._monkeypatch = monkeypatch
        self.point_at(self.data, source)
        monkeypatch.setenv("BACKUP_DIR", str(self.backups))

    def point_at(self, data: Path, database: Secret) -> None:
        self._monkeypatch.setenv("DATA_DIR", str(data))
        self._monkeypatch.setenv("DATABASE_URL", database.get_secret_value())

    def back_up(self) -> Path:
        assert main(["backup"]) == 0
        return max(self.backups.glob("*.zip"))


@pytest.fixture
def factory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, empty_database: Secret
) -> Factory:
    postgres.migrate(empty_database)
    run_sql(empty_database, ROWS)
    return Factory(tmp_path, empty_database, monkeypatch)


@pytest.fixture
def another(databases: TestDatabases) -> Callable[[], Secret]:
    def make() -> Secret:
        return databases.create(f"other_{uuid.uuid4().hex}")

    return make


def test_round_trip(
    factory: Factory,
    another: Callable[[], Secret],
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    before = rows_of(factory.database)
    assert all(before.values()), "a table without a row proves nothing"
    path = factory.back_up()
    target, database = tmp_path / "restored", another()
    factory.point_at(target, database)

    assert main(["restore"]) == 0

    held = {
        name: content
        for name, content in files_of(target).items()
        if not name.endswith("lock")
    }
    assert held == INCLUDED
    assert rows_of(database) == before
    out = capsys.readouterr().out
    assert f"Using: {path.name}" in out
    assert "check ElevenLabs and TikTok" in out
    run_sql(
        database,
        "INSERT INTO serials (channel_id, slug, status) VALUES ('c', 'owl', 'vision')",
    )


def test_list_needs_only_the_backup_folder(
    factory: Factory,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    path = factory.back_up()
    monkeypatch.delenv("DATA_DIR")
    monkeypatch.delenv("DATABASE_URL")
    capsys.readouterr()

    assert main(["restore", "--list"]) == 0

    assert capsys.readouterr().out.startswith(f"{path.name}  ")


def rewritten(path: Path, change: Callable[[str, bytes], tuple[str, bytes]]) -> None:
    with zipfile.ZipFile(path) as archive:
        entries = [(name, archive.read(name)) for name in archive.namelist()]
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in entries:
            name, content = change(name, content)
            if name:
                archive.writestr(name, content)


def _truncate(path: Path) -> None:
    path.write_bytes(path.read_bytes()[:-100])


def _change_a_byte(path: Path) -> None:
    with changed_byte(path, b"files/serials/fox/vision.md"):
        damaged = path.read_bytes()
    path.write_bytes(damaged)


def _drop_an_entry(path: Path) -> None:
    rewritten(
        path,
        lambda name, content: ("" if name == "files/voices.json" else name, content),
    )


def _climb(path: Path) -> None:
    def change(name: str, content: bytes) -> tuple[str, bytes]:
        if name == "files/voices.json":
            return "files/memory/../../escaped", content
        if name == "manifest.json":
            listed = json.loads(content)
            entries = listed["entries"]
            entries["files/memory/../../escaped"] = entries.pop("files/voices.json")
            return name, json.dumps(listed).encode()
        return name, content

    rewritten(path, change)


@pytest.mark.parametrize("damage", [_change_a_byte, _truncate, _drop_an_entry, _climb])
def test_damaged_backup_changes_nothing(
    damage: Callable[[Path], None],
    factory: Factory,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    damage(factory.back_up())
    (factory.data / "serials" / "fox" / "vision.md").write_bytes(b"changed")
    before = files_of(tmp_path / "data"), rows_of(factory.database)

    assert main(["restore", "--overwrite"]) == 1

    assert "is damaged" in capsys.readouterr().err
    assert (files_of(tmp_path / "data"), rows_of(factory.database)) == before
    assert not (tmp_path / "escaped").exists()


def test_the_newest_damaged_backup_is_not_passed_over(
    factory: Factory, capsys: pytest.CaptureFixture[str]
) -> None:
    older = factory.back_up()
    _truncate(factory.back_up())

    assert main(["restore", "--overwrite"]) == 1
    assert "is damaged" in capsys.readouterr().err
    assert main(["restore", "--from", older.name, "--overwrite"]) == 0


def test_existing_data_needs_overwrite(
    factory: Factory,
    another: Callable[[], Secret],
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    factory.back_up()
    fresh = tmp_path / "fresh"
    empty = another()
    postgres.migrate(empty)

    # Only the folder holds data.
    write_files(fresh, {"sfx/mine.wav": b"audio"})
    factory.point_at(fresh, empty)
    assert main(["restore"]) == 1
    error = capsys.readouterr().err
    assert "DATA_DIR holds files" in error
    assert "database" not in error
    assert not any(rows_of(empty).values())

    # Only the database does.
    before = rows_of(factory.database)
    other = tmp_path / "other"
    factory.point_at(other, factory.database)
    assert main(["restore"]) == 1
    error = capsys.readouterr().err
    assert "DATABASE_URL holds rows" in error
    assert "DATA_DIR" not in error
    assert not DataFolder(
        other, ["pipeline.lock", "render.lock", "telegram-bot.lock", "voice/lock"]
    ).holds_data()
    assert rows_of(factory.database) == before

    # A folder from `init` and a migrated database without rows are empty.
    made = tmp_path / "made"
    factory.point_at(made, empty)
    assert main(["init"]) == 0
    assert main(["restore"]) == 0
    assert rows_of(empty) == before


def test_overwrite(factory: Factory) -> None:
    before = rows_of(factory.database)
    factory.back_up()
    script = factory.data / "serials" / "fox" / "vision.md"
    script.write_bytes(b"changed")
    newer = factory.data / "serials" / "fox" / "episodes" / "ep-01" / "script.md"
    newer.write_bytes(b"newer")
    video = factory.data / "serials/fox/episodes/ep-01/out/episode.mp4"
    run_sql(factory.database, "DELETE FROM telegram_messages")
    run_sql(factory.database, "UPDATE usage SET key = 'changed'")

    assert main(["restore", "--overwrite"]) == 0

    assert script.read_bytes() == INCLUDED["serials/fox/vision.md"]
    assert not newer.exists()
    assert video.read_bytes() == b"video"
    assert (factory.data / "sfx" / "beep.wav").exists()
    assert rows_of(factory.database) == before


def test_a_database_of_someone_else_is_refused(
    factory: Factory,
    another: Callable[[], Secret],
    capsys: pytest.CaptureFixture[str],
) -> None:
    factory.back_up()
    foreign = another()
    run_sql(foreign, "CREATE TABLE mine (x integer)")
    factory.point_at(factory.data, foreign)

    assert main(["restore", "--overwrite"]) == 1

    assert "not the factory's" in capsys.readouterr().err
    assert rows_of(foreign) == {"mine": []}


def test_an_earlier_version_ends_fully_migrated(
    factory: Factory,
    another: Callable[[], Secret],
    tmp_path: Path,
) -> None:
    folder = tmp_path / "first"
    folder.mkdir()
    for path in sorted(migrator.MIGRATIONS.glob("*.sql"))[:2]:
        (folder / path.name).write_bytes(path.read_bytes())
    earlier = another()
    postgres.migrate(earlier, folder)
    run_sql(
        earlier,
        "INSERT INTO serials (channel_id, slug, status) VALUES ('c', 'fox', 'vision')",
    )
    factory.point_at(factory.data, earlier)
    factory.back_up()
    target = another()
    factory.point_at(tmp_path / "restored", target)

    assert main(["restore"]) == 0

    assert postgres.migrate(target) == []
    assert len(rows_of(target)["serials"]) == 1
    assert rows_of(target)["ideas"] == []


def test_a_newer_version_is_refused(
    factory: Factory, capsys: pytest.CaptureFixture[str]
) -> None:
    run_sql(factory.database, "INSERT INTO schema_migrations (version) VALUES (999)")
    factory.back_up()
    before = rows_of(factory.database)

    assert main(["restore", "--overwrite"]) == 1

    assert "newer version" in capsys.readouterr().err
    assert rows_of(factory.database) == before


@pytest.mark.parametrize(
    ("lock", "holder"),
    [
        ("pipeline.lock", "the pipeline"),
        ("render.lock", "a render"),
        ("telegram-bot.lock", "the Telegram bot"),
        ("voice/lock", "a voice or sound purchase"),
    ],
)
def test_refused_while_the_factory_runs(
    lock: str,
    holder: str,
    factory: Factory,
    capsys: pytest.CaptureFixture[str],
) -> None:
    factory.back_up()
    (factory.data / "serials" / "fox" / "vision.md").write_bytes(b"changed")

    def state() -> tuple[dict[str, bytes], dict[str, list[str]]]:
        files = files_of(factory.data)
        kept = {name: files[name] for name in files if not name.endswith("lock")}
        return kept, rows_of(factory.database)

    before = state()

    with file_lock(factory.data / lock):
        assert main(["restore", "--overwrite"]) == 1

    assert f"{holder} is running" in capsys.readouterr().err
    assert state() == before


def test_a_failure_midway_says_it_is_incomplete(
    factory: Factory,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    factory.back_up()

    def fail(*args: object) -> None:
        raise psycopg.OperationalError("made up")

    with monkeypatch.context() as patched:
        patched.setattr(DataFolder, "write", fail)
        assert main(["restore", "--overwrite"]) == 1
    error = capsys.readouterr().err
    assert "incomplete" in error
    assert "--overwrite" in error
    assert main(["restore", "--overwrite"]) == 0


def test_a_replace_waits_for_a_reader(tmp_path: Path) -> None:
    path = tmp_path / "file"
    path.write_bytes(b"old")
    reader = path.open("rb")
    threading.Timer(0.1, reader.close).start()
    write_atomically(path, b"new")
    assert path.read_bytes() == b"new"

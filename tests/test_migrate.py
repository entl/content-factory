import shutil
import threading
from pathlib import Path

import psycopg
import pytest

from content_factory.cli import main
from content_factory.errors import StorageError
from content_factory.settings import Secret
from content_factory.storage import migrator
from content_factory.storage.postgres import migrate, open_saver, open_store
from content_factory.storage.records import NewSerial

TABLES = {
    "serials",
    "episodes",
    "step_runs",
    "agent_runs",
    "decisions",
    "usage",
    "publications",
    "ideas",
    "telegram_messages",
    "draft_attempts",
    "trend_analyses",
    "design_jobs",
    "design_ties",
    "design_entries",
    "design_pictures",
}
# Created by the pipeline's checkpoint saver, not by a numbered file.
SAVER_TABLES = {
    "checkpoints",
    "checkpoint_blobs",
    "checkpoint_writes",
    "checkpoint_migrations",
}
ALL = [each.name for each in migrator.read_migrations(migrator.MIGRATIONS)]


def tables(address: Secret) -> set[str]:
    with psycopg.connect(address.get_secret_value()) as connection:
        rows = connection.execute(
            "SELECT tablename FROM pg_tables WHERE schemaname = 'public'"
        )
        return {name for (name,) in rows}


def versions(address: Secret) -> list[tuple[int, object]]:
    with psycopg.connect(address.get_secret_value()) as connection:
        return connection.execute(
            "SELECT version, applied_at FROM schema_migrations ORDER BY version"
        ).fetchall()


def test_migrate_creates_the_tables_and_then_changes_nothing(
    empty_database: Secret,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("DATABASE_URL", empty_database.get_secret_value())

    assert main(["migrate"]) == 0
    assert capsys.readouterr().out == "".join(f"Applied: {name}\n" for name in ALL)
    assert tables(empty_database) == TABLES | SAVER_TABLES | {"schema_migrations"}

    with open_store(empty_database) as store:
        added = store.serials.add(NewSerial(slug="kept", status="vision"))
    applied = versions(empty_database)

    assert main(["migrate"]) == 0
    assert capsys.readouterr().out == "The database is up to date.\n"
    assert versions(empty_database) == applied
    with open_store(empty_database) as store:
        assert store.serials.list_all() == [added]


@pytest.mark.parametrize("applied_before", [2, 7], ids=["at 0002", "at 0008"])
def test_an_older_database_gets_what_the_pipeline_needs(
    empty_database: Secret, applied_before: int
) -> None:
    older = migrator.read_migrations(migrator.MIGRATIONS)[:applied_before]
    with psycopg.connect(empty_database.get_secret_value()) as connection:
        migrator.apply(connection, older)

    assert migrate(empty_database) == ALL[applied_before:]
    assert tables(empty_database) == TABLES | SAVER_TABLES | {"schema_migrations"}
    applied = versions(empty_database)
    assert migrate(empty_database) == []
    assert versions(empty_database) == applied
    with open_saver(empty_database):
        pass


def test_without_the_savers_tables_the_error_names_the_command(
    empty_database: Secret,
) -> None:
    with psycopg.connect(empty_database.get_secret_value()) as connection:
        migrator.apply(connection, migrator.read_migrations(migrator.MIGRATIONS))

    with (
        pytest.raises(StorageError, match="content-factory migrate"),
        open_saver(empty_database),
    ):
        pass


def test_a_failing_migration_leaves_nothing_of_the_pending_ones(
    empty_database: Secret, tmp_path: Path
) -> None:
    folder = tmp_path / "migrations"
    shutil.copytree(migrator.MIGRATIONS, folder)
    (folder / "9998_good.sql").write_text("CREATE TABLE extra (id integer);")
    bad = folder / "9999_bad.sql"
    bad.write_text("CREATE TABLE other (id integer); SELECT * FROM nowhere;")

    with pytest.raises(StorageError, match=r"9999_bad\.sql failed: .*nowhere"):
        migrate(empty_database, folder)
    assert tables(empty_database) == set()

    # The same on a database that already has versions.
    migrate(empty_database)
    applied = versions(empty_database)
    with pytest.raises(StorageError):
        migrate(empty_database, folder)
    assert tables(empty_database) == TABLES | SAVER_TABLES | {"schema_migrations"}
    assert versions(empty_database) == applied


def test_two_runs_at_once_apply_each_migration_once(
    empty_database: Secret, tmp_path: Path
) -> None:
    folder = tmp_path / "migrations"
    shutil.copytree(migrator.MIGRATIONS, folder)
    # Keeps the first run inside its transaction while the second one arrives.
    (folder / "9999_slow.sql").write_text("SELECT pg_sleep(1);")
    start = threading.Barrier(2)
    results: list[list[str] | Exception] = []

    def run() -> None:
        start.wait()
        try:
            results.append(migrate(empty_database, folder))
        except StorageError as error:
            results.append(error)

    threads = [threading.Thread(target=run) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert sorted(results, key=repr) == sorted([[], [*ALL, "9999_slow.sql"]], key=repr)
    assert len(versions(empty_database)) == len(ALL) + 1


def test_a_database_at_0002_gets_the_telegram_table_and_its_rules(
    empty_database: Secret, tmp_path: Path
) -> None:
    folder = tmp_path / "migrations"
    folder.mkdir()
    for name in ALL[:2]:
        shutil.copy(migrator.MIGRATIONS / name, folder / name)
    migrate(empty_database, folder)

    assert migrate(empty_database) == ALL[2:]

    insert = (
        "INSERT INTO telegram_messages (bot_id, chat_id, message_id, "
        "decision_id, publication_id, has_buttons) VALUES ('1', 2, %s, {}, true)"
    )
    with psycopg.connect(
        empty_database.get_secret_value(), autocommit=True
    ) as connection:
        connection.execute(
            "INSERT INTO serials (channel_id, slug, status) "
            "VALUES ('c', 'fox', 'vision'); "
            "INSERT INTO episodes (channel_id, serial_id, number, status) "
            "VALUES ('c', 1, 1, 'draft_sent'); "
            "INSERT INTO publications (channel_id, episode_id, platform) "
            "VALUES ('c', 1, 'tiktok'); "
            "INSERT INTO decisions (channel_id, kind, subject, reason) "
            "VALUES ('c', 'approval', 's', 'r')"
        )
        connection.execute(insert.format("1, NULL").encode(), [3])
        for about, error in (
            ("1, 1", psycopg.errors.CheckViolation),
            ("NULL, NULL", psycopg.errors.CheckViolation),
        ):
            with pytest.raises(error):
                connection.execute(insert.format(about).encode(), [4])
        with pytest.raises(psycopg.errors.UniqueViolation):
            connection.execute(insert.format("NULL, 1").encode(), [3])


def test_a_wrongly_named_migration_is_refused(tmp_path: Path) -> None:
    (tmp_path / "2_oops.sql").write_text("")
    with pytest.raises(StorageError, match="2_oops"):
        migrator.read_migrations(tmp_path)


def test_two_migrations_with_the_same_number_are_refused(
    empty_database: Secret, tmp_path: Path
) -> None:
    (tmp_path / "0001_first.sql").write_text("CREATE TABLE first (id integer);")
    (tmp_path / "0001_second.sql").write_text("CREATE TABLE second (id integer);")

    with pytest.raises(StorageError, match=r"0001_first\.sql and 0001_second\.sql"):
        migrator.read_migrations(tmp_path)
    with pytest.raises(StorageError):
        migrate(empty_database, tmp_path)
    assert tables(empty_database) == set()


def test_an_idea_from_before_0008_is_the_owners(
    empty_database: Secret, tmp_path: Path
) -> None:
    folder = tmp_path / "migrations"
    folder.mkdir()
    before = [name for name in ALL if name < "0008"]
    for name in before:
        shutil.copy(migrator.MIGRATIONS / name, folder / name)
    migrate(empty_database, folder)
    with psycopg.connect(empty_database.get_secret_value()) as connection:
        connection.execute(
            "INSERT INTO ideas (channel_id, slug, path, status) "
            "VALUES ('default', 'fox', 'memory/ideas/fox.md', 'inbox')"
        )

    migrate(empty_database)

    with open_store(empty_database) as store:
        (idea,) = store.ideas.list_all()
    assert idea.origin == "owner"


def test_a_database_at_0004_keeps_its_publication(
    empty_database: Secret, tmp_path: Path
) -> None:
    folder = tmp_path / "migrations"
    folder.mkdir()
    for name in ALL[:4]:
        shutil.copy(migrator.MIGRATIONS / name, folder / name)
    migrate(empty_database, folder)
    with psycopg.connect(empty_database.get_secret_value()) as connection:
        connection.execute(
            "INSERT INTO serials (channel_id, slug, status) "
            "VALUES ('default', 'fox', 'production'); "
            "INSERT INTO episodes (channel_id, serial_id, number, status) "
            "VALUES ('default', 1, 1, 'draft_sent'); "
            "INSERT INTO publications (channel_id, episode_id, platform) "
            "VALUES ('default', 1, 'tiktok')"
        )

    assert migrate(empty_database) == ALL[4:]

    with open_store(empty_database) as store:
        (publication,) = store.publications.list_all()
    assert (publication.episode_id, publication.published_at) == (1, None)

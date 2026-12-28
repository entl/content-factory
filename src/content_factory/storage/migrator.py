"""Numbered SQL files, applied once each and recorded in `schema_migrations`."""

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import psycopg

from content_factory.errors import StorageError

MIGRATIONS = Path(__file__).with_name("migrations")

_FILE_NAME = re.compile(r"(\d{4})_[a-z0-9_]+\.sql")
# Any number nothing else in this database locks.
_LOCK = 4_021_000_001


@dataclass(frozen=True)
class Migration:
    version: int
    name: str
    sql: bytes


def read_migrations(folder: Path) -> list[Migration]:
    """The migrations of a folder, in version order."""
    found: dict[int, Migration] = {}
    for path in sorted(folder.glob("*.sql")):
        match = _FILE_NAME.fullmatch(path.name)
        if match is None:
            raise StorageError(f"not a migration file name: {path.name}")
        version = int(match[1])
        # Versions say what is applied, so one of the two would be skipped.
        if version in found:
            raise StorageError(
                f"two migrations have the same number: {found[version].name} "
                f"and {path.name}"
            )
        found[version] = Migration(version, path.name, path.read_bytes())
    return list(found.values())


def pending(
    connection: psycopg.Connection[Any], migrations: list[Migration]
) -> list[Migration]:
    exists = connection.execute(
        "SELECT to_regclass('schema_migrations') IS NOT NULL"
    ).fetchone()
    applied: set[int] = set()
    if exists == (True,):
        rows = connection.execute("SELECT version FROM schema_migrations")
        applied = {version for (version,) in rows}
    return [each for each in migrations if each.version not in applied]


def apply(
    connection: psycopg.Connection[Any], migrations: list[Migration]
) -> list[str]:
    """Apply what is pending and return the names.

    Call it inside one transaction: a failure then leaves nothing behind, and the
    lock that keeps a second run waiting is held until the commit.
    """
    connection.execute("SELECT pg_advisory_xact_lock(%s)", [_LOCK])
    connection.execute(
        "CREATE TABLE IF NOT EXISTS schema_migrations ("
        "version integer PRIMARY KEY, "
        "applied_at timestamptz NOT NULL DEFAULT statement_timestamp())"
    )
    names = []
    for migration in pending(connection, migrations):
        try:
            connection.execute(migration.sql)
        except psycopg.Error as error:
            # The server's summary only; it holds nothing about the connection.
            raise StorageError(
                f"migration {migration.name} failed: {error.diag.message_primary}"
            ) from None
        connection.execute(
            "INSERT INTO schema_migrations (version) VALUES (%s)", [migration.version]
        )
        names.append(migration.name)
    return names

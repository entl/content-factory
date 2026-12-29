"""Copying the whole database out and back in, over `COPY`."""

from collections.abc import Iterator
from contextlib import contextmanager
from graphlib import CycleError, TopologicalSorter
from pathlib import Path
from typing import Any

import psycopg
from langgraph.checkpoint.postgres import PostgresSaver
from psycopg import sql

from content_factory.backup.database import (
    BOOKKEEPING_TABLES,
    DatabaseState,
    SequencePosition,
    Table,
    TableSink,
    TableSource,
    Target,
)
from content_factory.errors import StorageError
from content_factory.settings import Secret
from content_factory.storage import migrator
from content_factory.storage.postgres import (
    connect,
    migrate,
    set_up_saver,
    storage_error,
)

_Connection = psycopg.Connection[Any]

_TABLES = """
SELECT c.relname FROM pg_class c
WHERE c.relnamespace = 'public'::regnamespace AND c.relkind = 'r'
ORDER BY c.relname
"""
# Without generated columns: the database fills those itself.
_COLUMNS = """
SELECT attname FROM pg_attribute
WHERE attrelid = format('public.%%I', %s::text)::regclass
    AND attnum > 0 AND NOT attisdropped AND attgenerated = ''
ORDER BY attnum
"""
_SEQUENCES = """
SELECT t.relname, a.attname, s.relname
FROM pg_depend d
JOIN pg_class s ON s.oid = d.objid AND s.relkind = 'S'
JOIN pg_class t ON t.oid = d.refobjid
JOIN pg_attribute a ON a.attrelid = d.refobjid AND a.attnum = d.refobjsubid
WHERE d.deptype IN ('a', 'i') AND t.relnamespace = 'public'::regnamespace
ORDER BY t.relname, a.attname
"""
_REFERENCES = """
SELECT child.relname, parent.relname
FROM pg_constraint c
JOIN pg_class child ON child.oid = c.conrelid
JOIN pg_class parent ON parent.oid = c.confrelid
WHERE c.contype = 'f' AND c.connamespace = 'public'::regnamespace
"""


@contextmanager
def _session(
    address: Secret, *, isolation: psycopg.IsolationLevel, read_only: bool
) -> Iterator[_Connection]:
    """One transaction, committed on normal exit and rolled back otherwise."""
    connection = connect(address)
    try:
        connection.isolation_level = isolation
        connection.read_only = read_only
        connection.execute("SET client_encoding TO 'UTF8'")
        with connection.transaction():
            yield connection
    except psycopg.Error as error:
        raise storage_error(error) from None
    finally:
        connection.close()


def _names(connection: _Connection, query: str, *params: object) -> list[str]:
    return [name for (name,) in connection.execute(query.encode(), params or None)]


def _copy_statement(table: str, columns: tuple[str, ...], way: str) -> sql.Composed:
    return sql.SQL("COPY {} ({}) " + way + " (FORMAT text)").format(
        sql.Identifier("public", table),
        sql.SQL(", ").join(map(sql.Identifier, columns)),
    )


class PostgresDatabase:
    def __init__(self, address: Secret, migrations: Path = migrator.MIGRATIONS) -> None:
        self._address = address
        self._folder = migrations

    def known_migrations(self) -> frozenset[int]:
        return frozenset(
            each.version for each in migrator.read_migrations(self._folder)
        )

    def known_saver_version(self) -> int:
        return len(PostgresSaver.MIGRATIONS) - 1

    def copy_out(self, sink: TableSink) -> DatabaseState:
        with _session(
            self._address,
            isolation=psycopg.IsolationLevel.REPEATABLE_READ,
            read_only=True,
        ) as connection:
            names = _names(connection, _TABLES)
            if "schema_migrations" not in names:
                raise StorageError(
                    "the database is not migrated; run `uv run content-factory migrate`"
                )
            # The first query fixed what the transaction sees.
            tables = tuple(self._copy_table(connection, name, sink) for name in names)
            return DatabaseState(
                tables=tables,
                sequences=self._sequences(connection),
                migrations=tuple(self._applied(connection)),
                saver_version=self._saver_version(connection, names),
            )

    def _copy_table(self, connection: _Connection, name: str, sink: TableSink) -> Table:
        columns = tuple(_names(connection, _COLUMNS, name))
        with sink(name) as write, connection.cursor() as cursor:
            with cursor.copy(_copy_statement(name, columns, "TO STDOUT")) as copy:
                for block in copy:
                    write(bytes(block))
            return Table(name, columns, cursor.rowcount)

    def _sequences(self, connection: _Connection) -> tuple[SequencePosition, ...]:
        positions = []
        for table, column, sequence in connection.execute(_SEQUENCES).fetchall():
            row = connection.execute(
                sql.SQL("SELECT last_value, is_called FROM {}").format(
                    sql.Identifier("public", sequence)
                )
            ).fetchone()
            assert row is not None  # a sequence always has its one row
            positions.append(SequencePosition(table, column, row[0], row[1]))
        return tuple(positions)

    def _applied(self, connection: _Connection) -> list[int]:
        rows = connection.execute(
            "SELECT version FROM schema_migrations ORDER BY version"
        )
        return [version for (version,) in rows]

    def _saver_version(self, connection: _Connection, tables: list[str]) -> int:
        if "checkpoint_migrations" not in tables:
            return -1
        row = connection.execute(
            "SELECT coalesce(max(v), -1) FROM checkpoint_migrations"
        ).fetchone()
        assert row is not None  # an aggregate always gives a row
        return int(row[0])

    def inspect(self) -> Target:
        with _session(
            self._address,
            isolation=psycopg.IsolationLevel.REPEATABLE_READ,
            read_only=True,
        ) as connection:
            names = _names(connection, _TABLES)
            is_foreign = bool(names) and "schema_migrations" not in names
            has_rows = any(
                connection.execute(
                    sql.SQL("SELECT EXISTS (SELECT FROM {})").format(
                        sql.Identifier("public", name)
                    )
                ).fetchone()
                == (True,)
                for name in names
                if name not in BOOKKEEPING_TABLES
            )
            return Target(is_foreign, has_rows)

    def restore(self, state: DatabaseState, source: TableSource) -> None:
        self._rebuild(state.migrations)
        # Outside a transaction: the saver builds its indexes concurrently.
        set_up_saver(self._address)
        self._load(state, source)
        migrate(self._address, self._folder)

    def _rebuild(self, versions: tuple[int, ...]) -> None:
        """An empty schema at the versions the copy was made at."""
        wanted = [
            each
            for each in migrator.read_migrations(self._folder)
            if each.version in versions
        ]
        with _session(
            self._address,
            isolation=psycopg.IsolationLevel.READ_COMMITTED,
            read_only=False,
        ) as connection:
            connection.execute("DROP SCHEMA public CASCADE")
            connection.execute("CREATE SCHEMA public")
            connection.execute("GRANT USAGE ON SCHEMA public TO PUBLIC")
            migrator.apply(connection, wanted)

    def _load(self, state: DatabaseState, source: TableSource) -> None:
        with _session(
            self._address,
            isolation=psycopg.IsolationLevel.READ_COMMITTED,
            read_only=False,
        ) as connection:
            for table in self._in_key_order(connection, state.tables):
                if table.name in BOOKKEEPING_TABLES:
                    continue
                statement = _copy_statement(table.name, table.columns, "FROM STDIN")
                with connection.cursor() as cursor, cursor.copy(statement) as copy:
                    for block in source(table.name):
                        copy.write(block)
            for position in state.sequences:
                connection.execute(
                    "SELECT setval(pg_get_serial_sequence("
                    "format('public.%%I', %s::text), %s), %s, %s)",
                    [
                        position.table,
                        position.column,
                        position.last_value,
                        position.is_called,
                    ],
                )

    def _in_key_order(
        self, connection: _Connection, tables: tuple[Table, ...]
    ) -> list[Table]:
        """The tables with every referenced one ahead of those that refer to it."""
        by_name = {table.name: table for table in tables}
        order: TopologicalSorter[str] = TopologicalSorter()
        for name in by_name:
            order.add(name)
        for child, parent in connection.execute(_REFERENCES).fetchall():
            # A table's references to itself are checked once all its rows are in.
            if child != parent and child in by_name and parent in by_name:
                order.add(child, parent)
        try:
            return [by_name[name] for name in order.static_order()]
        except CycleError:
            raise StorageError(
                "the tables refer to each other in a circle, so their rows "
                "cannot be loaded"
            ) from None

"""What backup and restore need from the database."""

from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager
from dataclasses import dataclass
from typing import Protocol

# What says which schema changes are applied; a restore writes these itself.
BOOKKEEPING_TABLES = frozenset({"schema_migrations", "checkpoint_migrations"})

# Opens the copy of one table; what it yields takes the table's blocks of data.
TableSink = Callable[[str], AbstractContextManager[Callable[[bytes], None]]]
# The blocks of data of one table's copy.
TableSource = Callable[[str], Iterator[bytes]]


@dataclass(frozen=True)
class Table:
    name: str
    columns: tuple[str, ...]
    rows: int


@dataclass(frozen=True)
class SequencePosition:
    """Where the numbering of a column stands."""

    table: str
    column: str
    last_value: int
    is_called: bool


@dataclass(frozen=True)
class DatabaseState:
    """Everything a copy of the database holds beside the tables' data."""

    tables: tuple[Table, ...]
    sequences: tuple[SequencePosition, ...]
    migrations: tuple[int, ...]
    saver_version: int


@dataclass(frozen=True)
class Target:
    """What is in a database that is to be restored into."""

    is_foreign: bool  # it has tables, and they are not the factory's
    has_rows: bool


class Database(Protocol):
    """Every method raises StorageError when the database fails."""

    def copy_out(self, sink: TableSink) -> DatabaseState:
        """Copy every table as it is at one moment."""
        ...

    def known_migrations(self) -> frozenset[int]: ...

    def known_saver_version(self) -> int: ...

    def inspect(self) -> Target: ...

    def restore(self, state: DatabaseState, source: TableSource) -> None:
        """Replace all the database holds, then bring it up to date."""
        ...

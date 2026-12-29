"""A real Postgres for the tests, from the `pixeltable-pgserver` dev dependency.

Each test process runs its own server on its own data folder and port, so
parallel workers and parallel jobs share nothing.
"""

import os
import subprocess
import sys
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path

import psycopg
import pytest
from psycopg import sql

from content_factory.settings import Secret
from content_factory.storage.postgres import migrate

# Teardown does not run when the test process is killed, and the server is not
# its child. This separate process outlives it and stops the server.
_WATCHDOG = """
import subprocess, sys
import psutil
try:
    psutil.Process(int(sys.argv[1])).wait()
except psutil.NoSuchProcess:
    pass
subprocess.run(sys.argv[2:], capture_output=True)
"""
# The migrations insert no rows, so an emptied database is like a new one. The
# `*_migrations` tables say what was applied and stay.
_EMPTY = """
DO $$ DECLARE tables text; BEGIN
    SELECT string_agg(quote_ident(tablename), ', ') INTO tables FROM pg_tables
    WHERE schemaname = 'public' AND tablename NOT LIKE '%migrations';
    EXECUTE 'TRUNCATE ' || tables || ' RESTART IDENTITY';
END $$
"""
_END_OTHER_SESSIONS = """
SELECT pg_terminate_backend(pid) FROM pg_stat_activity
WHERE datname = current_database() AND pid <> pg_backend_pid()
"""


@dataclass(frozen=True)
class TestDatabases:
    __test__ = False  # not a test class, whatever pytest reads into its name

    address_of: Callable[[str], str]

    def create(self, name: str) -> Secret:
        with psycopg.connect(self.address_of("postgres"), autocommit=True) as server:
            server.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        return Secret(self.address_of(name))

    def create_migrated(self, name: str) -> Secret:
        address = self.create(name)
        migrate(address)
        return address

    def emptied(self) -> Secret:
        """The server's one reused database: migrated, and emptied by this call.

        Creating a database takes several times as long as emptying one. Only for
        tests that change rows; anything else they change would stay.
        """
        address = self._reused
        with psycopg.connect(address.get_secret_value(), autocommit=True) as database:
            # A connection a test left behind would block the TRUNCATE.
            database.execute(_END_OTHER_SESSIONS)
            database.execute(_EMPTY)
        return address

    @cached_property
    def _reused(self) -> Secret:
        return self.create_migrated("reused")


@contextmanager
def running_databases(folder: Path) -> Iterator[TestDatabases]:
    """Start a server with its data in `folder`; stop it and delete the data."""
    pgdata = folder / "pgdata"
    stop: list[str] = []
    watchdog: subprocess.Popen[bytes] | None = None

    def shut_down() -> None:
        if watchdog is not None:
            subprocess.run(stop, capture_output=True, check=False)
            watchdog.kill()
            watchdog.wait()

    try:
        from pixeltable_pgserver.postgres_server import get_server

        server = get_server(pgdata, start=False, cleanup_mode="delete")
        # "immediate" skips the final flush to disk, which takes long with many
        # databases and protects nothing here.
        pg_ctl = str(server.bin_path / "pg_ctl")
        stop = [pg_ctl, "-D", str(pgdata), "-m", "immediate", "stop"]
        watchdog = _run_after_this_process(stop)
        # Ahead of start(), which holds a lock shared by every test process on
        # this PC: the slow initdb then does not make them wait for each other.
        server.ensure_pgdata_inited()
        server.start()
        _trade_durability_for_speed(server.get_uri())
    # Whatever it is, every test that needs the database has to fail with it.
    except Exception as error:  # noqa: BLE001
        shut_down()
        pytest.fail(
            f"the test Postgres server could not start ({error}); "
            f"see {pgdata / 'log'} and 'Test database' in AGENTS.md",
            pytrace=False,
        )
    try:
        yield TestDatabases(lambda name: server.get_uri(database=name))
    finally:
        shut_down()
        server.cleanup()  # deletes the data


def _trade_durability_for_speed(address: str) -> None:
    with psycopg.connect(address, autocommit=True) as server:
        server.execute("ALTER SYSTEM SET fsync = off")
        server.execute("SELECT pg_reload_conf()")


def _run_after_this_process(command: list[str]) -> subprocess.Popen[bytes]:
    return subprocess.Popen(
        [sys.executable, "-c", _WATCHDOG, str(os.getpid()), *command],
        cwd=sys.prefix,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        # Ctrl+C in the terminal must not take the watchdog with it.
        start_new_session=True,
        creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
    )

import socket
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import NoReturn

import pytest
from fake_telegram import FakeTelegram, World
from fakes import Fake
from postgres_server import TestDatabases, running_databases

from content_factory import agent_run
from content_factory.settings import VARIABLES, Secret
from content_factory.storage.postgres import migrate
from content_factory.telegram import https_client


@pytest.fixture(autouse=True)
def isolated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Hide the developer's variables, `.env` and Claude Code from every test."""
    for variable in VARIABLES:
        monkeypatch.delenv(variable.name, raising=False)
    monkeypatch.setattr(agent_run, "CLAUDE", ("no-claude-in-tests",))
    monkeypatch.chdir(tmp_path)


@pytest.fixture
def fake(tmp_path: Path) -> Fake:
    return Fake(tmp_path / "fake")


@pytest.fixture(autouse=True)
def no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fail any test that opens a real connection or looks up a host."""

    def refuse(*args: object, **kwargs: object) -> NoReturn:
        # Not an Exception, so code that catches network errors cannot hide it.
        pytest.fail("a test tried to use the network")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket.socket, "connect_ex", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)


@pytest.fixture(scope="session")
def databases(tmp_path_factory: pytest.TempPathFactory) -> Iterator[TestDatabases]:
    """This test process's own Postgres server, started when first needed."""
    with running_databases(tmp_path_factory.mktemp("postgres")) as server:
        yield server


@pytest.fixture
def empty_database(databases: TestDatabases) -> Secret:
    """The address of a new database with nothing in it."""
    return databases.create(f"test_{uuid.uuid4().hex}")


@pytest.fixture
def database(empty_database: Secret) -> Secret:
    """The address of a new, migrated database."""
    migrate(empty_database)
    return empty_database


@pytest.fixture
def telegram(monkeypatch: pytest.MonkeyPatch) -> FakeTelegram:
    server = FakeTelegram()
    monkeypatch.setattr(https_client, "HTTPSConnection", server)
    return server


@pytest.fixture
def world(database: Secret, tmp_path: Path, telegram: FakeTelegram) -> World:
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    return World(database, data_dir, telegram)

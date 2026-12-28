import socket
from pathlib import Path
from typing import NoReturn

import pytest
from fakes import Fake

from content_factory import agent_run
from content_factory.settings import VARIABLES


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

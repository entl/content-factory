from pathlib import Path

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

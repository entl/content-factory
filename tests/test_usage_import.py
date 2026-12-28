import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from content_factory.cli import main
from content_factory.ledger import Ledger, lock
from content_factory.settings import Secret
from content_factory.storage.postgres import open_store


@pytest.fixture
def folder(tmp_path: Path, database: Secret, monkeypatch: pytest.MonkeyPatch) -> Path:
    """`DATA_DIR/voice`, with both settings of the import."""
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("DATABASE_URL", database.get_secret_value())
    voice = tmp_path / "data" / "voice"
    voice.mkdir(parents=True)
    return voice


def write_ledger(folder: Path) -> str:
    """One request of each kind; return the ID of the one without an outcome."""
    ledger = Ledger(folder / "usage.jsonl")
    for outcome, credits in (
        ("bought", 11),
        ("not sent", 0),
        ("rejected", 2),
        ("unknown", 13),
    ):
        number = ledger.start(f"key {outcome}", 100)
        ledger.finish(number, outcome, credits, estimated=False)
    return ledger.start("key open", 17)


def month_credits(database: Secret) -> int:
    with open_store(database) as store:
        return store.usage.month_credits("elevenlabs")


def counts(capsys: pytest.CaptureFixture[str]) -> str:
    return capsys.readouterr().out.replace("\n", "; ")


def test_import(
    folder: Path, database: Secret, capsys: pytest.CaptureFixture[str]
) -> None:
    open_request = write_ledger(folder)
    path = folder / "usage.jsonl"
    before = path.read_bytes()
    total = Ledger(path).month_credits()
    assert total == 11 + 2 + 13 + 17

    assert main(["import-voice-usage"]) == 0
    assert counts(capsys) == "Added: 5; Updated: 0; Unchanged: 0; "
    assert month_credits(database) == total
    with open_store(database) as store:
        entries = Ledger(path).requests()
        for request_id, request in entries.items():
            stored = store.usage.find("elevenlabs", request_id)
            assert stored is not None
            assert stored.channel_id == "default"
            assert stored.requested_at == request.time
            assert (stored.key, stored.estimate) == (request.key, request.estimate)
            assert stored.credits == request.credits
            expected = None if request_id == open_request else request.outcome
            assert stored.outcome == expected

    assert main(["import-voice-usage"]) == 0
    assert counts(capsys) == "Added: 0; Updated: 0; Unchanged: 5; "
    assert month_credits(database) == total
    assert path.read_bytes() == before

    Ledger(path).finish(open_request, "bought", 19, estimated=False)
    assert main(["import-voice-usage"]) == 0
    assert counts(capsys) == "Added: 0; Updated: 1; Unchanged: 4; "
    assert month_credits(database) == Ledger(path).month_credits() == total + 2


def test_a_recorded_outcome_is_never_changed_or_removed(
    folder: Path, database: Secret, capsys: pytest.CaptureFixture[str]
) -> None:
    path = folder / "usage.jsonl"
    time = (datetime.now(UTC) - timedelta(seconds=1)).isoformat()
    request: dict[str, Any] = {"id": "a", "time": time, "key": "k", "estimate": 5}

    def write(*entries: dict[str, Any]) -> None:
        path.write_text("".join(json.dumps(each) + "\n" for each in entries))

    write(request, {"id": "a", "outcome": "bought", "credits": 3})
    assert main(["import-voice-usage"]) == 0
    for changed in (
        [request, {"id": "a", "outcome": "rejected", "credits": 0}],
        [request],
    ):
        write(*changed)
        assert main(["import-voice-usage"]) == 0
        assert month_credits(database) == 3
    assert "Updated: 1" not in capsys.readouterr().out


def test_a_broken_line_imports_nothing(
    folder: Path, database: Secret, capsys: pytest.CaptureFixture[str]
) -> None:
    write_ledger(folder)
    path = folder / "usage.jsonl"
    with path.open("ab") as file:
        file.write(b"broken\n")
    before = path.read_bytes()

    assert main(["import-voice-usage"]) == 1
    assert "line 10 cannot be read" in capsys.readouterr().err
    assert month_credits(database) == 0
    assert path.read_bytes() == before


def test_a_held_lock_imports_nothing(
    folder: Path, database: Secret, capsys: pytest.CaptureFixture[str]
) -> None:
    write_ledger(folder)
    with lock(folder):
        assert main(["import-voice-usage"]) == 1
    assert "another voice run" in capsys.readouterr().err
    assert month_credits(database) == 0


def test_a_refused_request_imports_nothing(
    folder: Path, database: Secret, capsys: pytest.CaptureFixture[str]
) -> None:
    write_ledger(folder)
    ledger = Ledger(folder / "usage.jsonl")
    ledger.start("too big for the column", 2**63)

    assert main(["import-voice-usage"]) == 1
    assert capsys.readouterr().err.startswith("error: database error: ")
    assert month_credits(database) == 0


@pytest.mark.parametrize("create_folder", [True, False])
def test_no_ledger(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    create_folder: bool,
) -> None:
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@127.0.0.1:1/none")
    if create_folder:
        (tmp_path / "data" / "voice").mkdir(parents=True)

    assert main(["import-voice-usage"]) == 0
    assert "Nothing to import" in capsys.readouterr().out

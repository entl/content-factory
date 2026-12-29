import ast
import socket
import time
import traceback
from collections.abc import Iterator
from pathlib import Path

import pytest

from content_factory.cli import main
from content_factory.errors import StorageError
from content_factory.settings import Secret
from content_factory.storage import postgres

PASSWORD = "Sup3rSecretPassw0rd"
UNREACHABLE = f"postgresql://owner:{PASSWORD}@127.0.0.1:1/factory"
MALFORMED = [
    f"postgresql://owner:{PASSWORD}@127.0.0.1:port/factory",
    f"postgresql://owner:{PASSWORD}@[::1/factory",
    f"postgres//owner:{PASSWORD}@127.0.0.1/factory",
    f"host=127.0.0.1 password={PASSWORD} no_such_option=1",
    f"password='{PASSWORD}",
]
COMMANDS = ["migrate", "import-voice-usage"]


@pytest.fixture(autouse=True)
def ledger(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A ledger, so that the import has a reason to reach for the database."""
    voice = tmp_path / "data" / "voice"
    voice.mkdir(parents=True)
    (voice / "usage.jsonl").write_bytes(b"")
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))


def run_failing(
    command: str,
    address: str,
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
) -> str:
    monkeypatch.setenv("DATABASE_URL", address)
    assert main([command]) == 1
    out, err = capfd.readouterr()
    assert out == ""
    assert err.startswith("error: ")
    assert err.count("\n") == 1
    for secret in (PASSWORD, address, "127.0.0.1", "owner"):
        assert secret not in err
    return err


# Giving up on a closed port takes Windows 2 s, so only one command tries it.
@pytest.mark.parametrize(
    ("command", "address"),
    [
        ("migrate", UNREACHABLE),
        *((command, address) for command in COMMANDS for address in MALFORMED),
    ],
)
def test_no_connection(
    command: str,
    address: str,
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
) -> None:
    error = run_failing(command, address, monkeypatch, capfd)
    assert "DATABASE_URL cannot be used or the database server" in error


@pytest.mark.parametrize("address", [UNREACHABLE, *MALFORMED])
def test_traceback_and_repr_hold_no_secret(address: str) -> None:
    with pytest.raises(StorageError) as error:
        postgres.migrate(Secret(address))
    shown = "".join(traceback.format_exception(error.value)) + repr(error.value)
    assert PASSWORD not in shown
    assert address not in shown


@pytest.fixture
def silent_server() -> Iterator[int]:
    """The port of a server that accepts connections and never answers."""
    with socket.socket() as server:
        server.bind(("127.0.0.1", 0))
        server.listen()
        yield server.getsockname()[1]


def test_connecting_gives_up(
    silent_server: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert postgres._CONNECT_SECONDS <= 10
    monkeypatch.setattr(postgres, "_CONNECT_SECONDS", 0.5)
    start = time.monotonic()
    with pytest.raises(StorageError, match="cannot connect"):
        postgres.migrate(
            Secret(f"postgresql://u:{PASSWORD}@127.0.0.1:{silent_server}/x")
        )
    assert time.monotonic() - start < 1.5


def test_unmigrated_database_names_the_command(
    empty_database: Secret,
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
) -> None:
    error = run_failing(
        "import-voice-usage",
        empty_database.get_secret_value(),
        monkeypatch,
        capfd,
    )
    assert "not migrated" in error
    assert "content-factory migrate" in error


def test_only_the_postgres_modules_import_psycopg() -> None:
    package = Path(__file__).resolve().parents[1] / "src" / "content_factory"
    importers = set()
    for path in package.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                names = [node.module or ""]
            else:
                continue
            if any(name.split(".")[0] == "psycopg" for name in names):
                importers.add(path.relative_to(package).as_posix())
    assert importers == {
        "storage/database_copy.py",
        "storage/migrator.py",
        "storage/postgres.py",
    }

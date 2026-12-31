from pathlib import Path

import pytest

from content_factory.cli import main

FOLDERS = {
    "policy",
    "memory",
    "memory/trends",
    "memory/trends/archive",
    "memory/ideas",
    "memory/suggestions",
    "memory/lessons",
    "memory/playbook",
    "designs",
    "design-jobs",
    "design-pictures",
    "sfx",
    "serials",
    "voice",
}


def tree(root: Path) -> set[str]:
    return {path.relative_to(root).as_posix() for path in root.rglob("*")}


@pytest.fixture
def data_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "content data"
    monkeypatch.setenv("DATA_DIR", str(path))
    return path


def test_help_lists_init(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exit_info:
        main(["--help"])
    assert exit_info.value.code == 0
    out = capsys.readouterr().out
    assert "init" in out
    assert "analyse-trends" in out


def test_creates_exactly_the_layout(
    data_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["init"]) == 0
    assert tree(data_dir) == FOLDERS
    assert all(path.is_dir() for path in data_dir.rglob("*"))
    out = capsys.readouterr().out
    assert str(data_dir) in out
    assert "Folders created: 15" in out


def test_creates_missing_parents(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    data_dir = tmp_path / "not yet" / "data"
    monkeypatch.setenv("DATA_DIR", str(data_dir))
    assert main(["init"]) == 0
    assert tree(data_dir) == FOLDERS


def test_second_run_changes_nothing(
    data_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["init"]) == 0
    capsys.readouterr()
    assert main(["init"]) == 0
    assert "Nothing to create." in capsys.readouterr().out


def test_second_run_restores_only_missing_folders(data_dir: Path) -> None:
    assert main(["init"]) == 0
    policy = data_dir / "policy" / "policy.md"
    policy.write_bytes(b"keep me\r\n")
    (data_dir / "sfx").rmdir()

    assert main(["init"]) == 0
    assert policy.read_bytes() == b"keep me\r\n"
    assert (data_dir / "sfx").is_dir()


@pytest.mark.parametrize("name", ["", "designs", "memory", "memory/trends"])
def test_file_in_the_way(
    data_dir: Path, name: str, capsys: pytest.CaptureFixture[str]
) -> None:
    blocker = data_dir / name
    blocker.parent.mkdir(parents=True, exist_ok=True)
    blocker.write_text("mine")

    assert main(["init"]) != 0
    error = capsys.readouterr().err
    assert str(blocker) in error
    assert "Traceback" not in error
    assert blocker.read_text() == "mine"


@pytest.mark.parametrize("value", [None, "", "  "])
def test_data_dir_missing(
    value: str | None,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    if value is not None:
        monkeypatch.setenv("DATA_DIR", value)

    assert main(["init"]) != 0
    error = capsys.readouterr().err
    assert "DATA_DIR" in error
    assert ".env.example" in error
    assert "Traceback" not in error
    for other in ("DATABASE_URL", "ELEVENLABS", "VOICE", "SFX", "TELEGRAM", "POSTIZ"):
        assert other not in error


def test_data_dir_relative(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("DATA_DIR", "data")
    assert main(["init"]) != 0
    assert "DATA_DIR must be an absolute path" in capsys.readouterr().err
    assert tree(tmp_path) == set()


def test_data_dir_from_env_file(tmp_path: Path) -> None:
    data_dir = tmp_path / "from file"
    Path(".env").write_text(f"DATA_DIR={data_dir}\n", encoding="utf-8")
    assert main(["init"]) == 0
    assert tree(data_dir) == FOLDERS


def test_environment_overrides_env_file(tmp_path: Path, data_dir: Path) -> None:
    ignored = tmp_path / "ignored"
    Path(".env").write_text(f"DATA_DIR={ignored}\n", encoding="utf-8")
    assert main(["init"]) == 0
    assert data_dir.is_dir()
    assert not ignored.exists()


def test_unused_invalid_variable(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ELEVENLABS_MONTHLY_CREDITS", "abc")
    assert main(["init"]) == 0

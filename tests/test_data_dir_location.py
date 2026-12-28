"""DATA_DIR must be outside the repository.

Every test that could create folders uses a stand-in repository, so a broken
check cannot write into the real one.
"""

import os
import sys
from pathlib import Path

import pytest

from content_factory import settings as config
from content_factory.cli import main
from content_factory.settings import load_settings

if sys.platform == "win32":
    import _winapi

windows_only = pytest.mark.skipif(sys.platform != "win32", reason="Windows paths")


def link_folder(link: Path, target: Path) -> None:
    # A junction needs no administrator rights; a Windows symlink does.
    if sys.platform == "win32":
        _winapi.CreateJunction(str(target), str(link))
    else:
        link.symlink_to(target, target_is_directory=True)


def checkout_at(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Make the settings module look as if it runs from the checkout `root`."""
    module = root / "src" / "content_factory" / "settings.py"
    module.parent.mkdir(parents=True)
    module.touch()
    monkeypatch.setattr(config, "__file__", str(module))


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "repo"
    (root / ".git").mkdir(parents=True)
    (root / "docs").mkdir()
    checkout_at(root, monkeypatch)
    return root


def entries(root: Path) -> set[Path]:
    return set(root.rglob("*"))


def assert_rejected(
    value: str | Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("DATA_DIR", str(value))
    before = entries(tmp_path)
    assert main(["init"]) == 1
    error = capsys.readouterr().err
    assert error == "error: DATA_DIR must be a folder outside the repository\n"
    assert entries(tmp_path) == before


@pytest.mark.parametrize("name", ["", "docs", "not/yet/there", "data", ".git"])
def test_inside_repository(
    name: str,
    repo: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert_rejected(repo / name, tmp_path, monkeypatch, capsys)


def test_dot_dot_into_repository(
    repo: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    value = tmp_path / "outside" / ".." / "repo" / "data"
    assert_rejected(value, tmp_path, monkeypatch, capsys)


@pytest.mark.parametrize("target", ["", "docs"])
@pytest.mark.parametrize("rest", ["", "missing"])
def test_link_into_repository(
    target: str,
    rest: str,
    repo: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    link = tmp_path / "link"
    link_folder(link, repo / target)
    assert_rejected(link / rest, tmp_path, monkeypatch, capsys)


@windows_only
@pytest.mark.parametrize("name", ["", "docs", "missing"])
def test_changed_letter_case(
    name: str,
    repo: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    value = str(repo / name).swapcase()
    assert_rejected(value, tmp_path, monkeypatch, capsys)


@windows_only
@pytest.mark.parametrize("name", ["", "docs", "missing"])
def test_extended_length_prefix(
    name: str,
    repo: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    value = f"\\\\?\\{repo / name}"
    assert_rejected(value, tmp_path, monkeypatch, capsys)


@pytest.mark.parametrize("relative", [False, True], ids=["absolute", "relative"])
@pytest.mark.parametrize(
    "name", ["", "data", ".worktrees/job", ".worktrees/job/data", ".worktrees/other"]
)
def test_from_a_worktree(
    name: str,
    relative: bool,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    main_checkout = tmp_path / "repo"
    git_dir = main_checkout / ".git" / "worktrees" / "job"
    git_dir.mkdir(parents=True)
    worktree = main_checkout / ".worktrees" / "job"
    checkout_at(worktree, monkeypatch)
    link = os.path.relpath(git_dir, worktree) if relative else git_dir.as_posix()
    (worktree / ".git").write_text(f"gitdir: {link}\n", encoding="utf-8")

    # The current directory, tmp_path, is outside the repository.
    assert_rejected(main_checkout / name, tmp_path, monkeypatch, capsys)


@pytest.mark.parametrize("name", ["outside", "repo-data"])
def test_outside_repository(
    name: str, repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    data_dir = tmp_path / name
    monkeypatch.setenv("DATA_DIR", str(data_dir))
    assert main(["init"]) == 0
    assert (data_dir / "policy").is_dir()


def test_repository_parent_is_accepted(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DATA_DIR", str(repo.parent))
    assert load_settings(config.DATA_DIR)[config.DATA_DIR] == repo.parent.resolve()


def test_creates_only_the_checked_path(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    value = repo / "missing" / ".." / ".." / "outside"
    monkeypatch.setenv("DATA_DIR", str(value))
    assert main(["init"]) == 0
    assert (tmp_path / "outside" / "policy").is_dir()
    assert not (repo / "missing").exists()


@pytest.mark.parametrize("rest", ["", "missing"])
def test_link_loop(
    rest: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    first, second = tmp_path / "first", tmp_path / "second"
    second.mkdir()
    link_folder(first, second)
    second.rmdir()
    link_folder(second, first)
    monkeypatch.setenv("DATA_DIR", str(first / rest))

    assert main(["init"]) == 1
    error = capsys.readouterr().err
    assert error.startswith("error: ")
    assert "Traceback" not in error


def test_other_settings_ignore_a_bad_data_dir(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DATA_DIR", str(repo))
    monkeypatch.setenv("POSTIZ_URL", "http://postiz")
    assert load_settings(config.POSTIZ_URL)[config.POSTIZ_URL] == "http://postiz"

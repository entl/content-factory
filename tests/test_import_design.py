"""`content-factory import-design`, with a made-up ai-videos folder."""

import os
from pathlib import Path, PurePosixPath

import pytest
from test_data_dir_location import link_folder

from content_factory import import_design as importer
from content_factory.cli import main

SOURCE_FILES = {
    "styles/v1/STYLE.md": "made-up style one",
    "styles/v2/STYLE.md": "made-up style two",
    "_shared/v1/package.json": "{}",
    "_shared/v1/package-lock.json": "lock",
    "_shared/v1/src/parts/shape.js": "shape",
    "_shared/v2/main.js": "main",
    ".claude/sfx/beep.wav": "beep",
    ".claude/sfx/ui/click.wav": "click",
}
IMPORTED = {
    "designs/v1/DESIGN.md": "styles/v1/STYLE.md",
    "designs/v1/kit/package.json": "_shared/v1/package.json",
    "designs/v1/kit/package-lock.json": "_shared/v1/package-lock.json",
    "designs/v1/kit/src/parts/shape.js": "_shared/v1/src/parts/shape.js",
    "sfx/beep.wav": ".claude/sfx/beep.wav",
    "sfx/ui/click.wav": ".claude/sfx/ui/click.wav",
}


def write(root: Path, name: str, text: str) -> None:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def read(root: Path, name: str) -> str:
    return (root / name).read_text(encoding="utf-8")


def snapshot(root: Path) -> dict[str, tuple[bytes | None, int]]:
    """Every path under `root`, with its content and modification time."""
    return {
        path.relative_to(root).as_posix(): (
            path.read_bytes() if path.is_file() else None,
            path.stat().st_mtime_ns,
        )
        for path in root.rglob("*")
    }


@pytest.fixture
def source_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The configured source folder, before anything is written to it."""
    root = tmp_path / "source"
    monkeypatch.setenv("AI_VIDEOS_DIR", str(root))
    return root


@pytest.fixture
def source(source_root: Path) -> Path:
    for name, text in SOURCE_FILES.items():
        write(source_root, name, text)
    return source_root


def write_source_apart(root: Path, part: str, part_at: Path) -> None:
    """Write the source with `part`, a file or folder of it, at `part_at`.

    Writing it there from the start avoids renaming it afterwards: Windows
    refuses to rename a folder while any program has a file in it open, and a
    virus scanner opens files that were just written.
    """
    # The folder that holds `part` is there even when nothing else is in it.
    (root / part).parent.mkdir(parents=True, exist_ok=True)
    for name, text in SOURCE_FILES.items():
        path = PurePosixPath(name)
        if path.is_relative_to(part):
            target = part_at / path.relative_to(part)
        else:
            target = root / path
        write(target.parent, target.name, text)


@pytest.fixture
def data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "data"
    monkeypatch.setenv("DATA_DIR", str(root))
    return root


def run(*args: str) -> int:
    return main(["import-design", *(args or ("v1",))])


def test_first_import(
    source: Path, data: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run() == 0
    for destination, origin in IMPORTED.items():
        assert (data / destination).read_bytes() == (source / origin).read_bytes()
    assert capsys.readouterr().out == (
        "Instructions copied: 1\nKit files copied: 3\nSounds copied: 2\n"
    )

    assert run() == 0
    assert capsys.readouterr().out == (
        "Instructions copied: 0\nKit files copied: 0\nSounds copied: 0\n"
    )


@pytest.mark.parametrize("name", sorted(importer.SKIPPED_FOLDERS))
def test_generated_folders_are_skipped(
    name: str, source: Path, data: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    write(source, f"_shared/v1/{name}/x", "generated")
    write(source, f"_shared/v1/src/{name}/x", "generated")

    assert run() == 0
    output = capsys.readouterr().out
    for skipped in (f"_shared/v1/{name}/", f"_shared/v1/src/{name}/"):
        assert f"  {skipped}\n" in output
    assert not list(data.rglob(name))


def test_source_is_not_touched(source: Path, data: Path) -> None:
    before = snapshot(source)
    assert run() == 0
    write(data, "designs/v1/DESIGN.md", "owner")
    assert run() == 1
    assert run("v1", "--force") == 0
    assert snapshot(source) == before


@pytest.mark.parametrize("value", ["..", "../v6", "a/b", "a\\b", "C:x", "/v1", ""])
def test_bad_id(value: str, source: Path, data: Path, tmp_path: Path) -> None:
    before = snapshot(tmp_path)
    with pytest.raises(SystemExit) as error:
        run(value)
    assert error.value.code == 2
    assert snapshot(tmp_path) == before


def assert_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], *args: str
) -> str:
    before = snapshot(tmp_path)
    assert run(*args) == 1
    error = capsys.readouterr().err
    assert error.startswith("error: ")
    assert snapshot(tmp_path) == before
    return error


@pytest.mark.parametrize("value", [None, "source", "{tmp}/absent"])
def test_bad_source_setting(
    value: str | None,
    source: Path,
    data: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    if value is None:
        monkeypatch.delenv("AI_VIDEOS_DIR")
    else:
        monkeypatch.setenv("AI_VIDEOS_DIR", value.format(tmp=tmp_path))
    assert "AI_VIDEOS_DIR" in assert_refused(tmp_path, capsys)


def test_unknown_design(
    source: Path, data: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert "v9 not found" in assert_refused(tmp_path, capsys, "v9")


@pytest.mark.parametrize("where", ["same", "data in source", "source in data"])
def test_overlapping_folders(
    where: str,
    source: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    data_dir = {"same": source, "data in source": source / "data"}.get(where, tmp_path)
    monkeypatch.setenv("DATA_DIR", str(data_dir))
    assert "contain each other" in assert_refused(tmp_path, capsys)


@pytest.mark.parametrize(
    ("removed", "name", "present"),
    [
        ("styles/v1/STYLE.md", "styles/v1/STYLE.md", "designs/v1/kit/package.json"),
        ("_shared/v1", "_shared/v1/", "designs/v1/DESIGN.md"),
        (".claude/sfx", ".claude/sfx/", "designs/v1/DESIGN.md"),
    ],
)
def test_missing_part(
    removed: str,
    name: str,
    present: str,
    source_root: Path,
    data: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    write_source_apart(source_root, removed, source_root / "moved-away")
    assert run() == 0
    assert f"Missing:\n  {name}\n" in capsys.readouterr().out
    assert (data / present).is_file()


@pytest.mark.parametrize("force", [[], ["--force"]], ids=["plain", "force"])
@pytest.mark.parametrize(
    "linked", ["designs", "designs/v1", "designs/v1/kit/src", "sfx"]
)
def test_link_in_data_dir(
    linked: str,
    force: list[str],
    source: Path,
    data: Path,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    outside = tmp_path / "outside"
    write(outside, "owner.txt", "owner")
    (data / linked).parent.mkdir(parents=True, exist_ok=True)
    link_folder(data / linked, outside)

    error = assert_refused(tmp_path, capsys, "v1", *force)
    assert str(data.resolve() / linked) in error


def test_links_in_the_source(
    source: Path, data: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    write(tmp_path, "elsewhere/secret.txt", "elsewhere")
    link_folder(source / "_shared/v1/linked", tmp_path / "elsewhere")

    assert run() == 0
    assert "  _shared/v1/linked (link)\n" in capsys.readouterr().out
    assert not (data / "designs/v1/kit/linked").exists()


@pytest.mark.parametrize("linked", ["_shared/v1", "_shared", ".claude", "styles/v1"])
def test_linked_source(
    linked: str,
    source_root: Path,
    data: Path,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    real = tmp_path / "real"
    write_source_apart(source_root, linked, real)
    link_folder(source_root / linked, real)
    assert "the source is a link" in assert_refused(tmp_path, capsys)


@pytest.mark.parametrize(
    ("name", "text"),
    [
        ("designs/v1/DESIGN.md", "owner"),
        ("designs/v1/kit/src/parts/shape.js", "owner"),
        ("designs/v1/kit/src/parts/shape.js", None),
    ],
    ids=["edited instructions", "edited kit file", "deleted kit file"],
)
def test_changed_design(
    name: str,
    text: str | None,
    source: Path,
    data: Path,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert run() == 0
    if text is None:
        (data / name).unlink()
    else:
        write(data, name, text)
    write(source, ".claude/sfx/beep.wav", "new beep")

    error = assert_refused(tmp_path, capsys)
    assert f"  {name}\n" in error
    assert "--force" in error

    assert run("v1", "--force") == 0
    assert (data / name).read_bytes() == (source / IMPORTED[name]).read_bytes()


def test_installing_and_rendering_is_not_a_change(source: Path, data: Path) -> None:
    assert run() == 0
    added = [
        "designs/v1/kit/node_modules/x",
        "designs/v1/kit/out/still.png",
        "designs/v1/kit/notes.txt",
    ]
    for name in added:
        write(data, name, "added")
    write(data, "designs/v1/kit/package-lock.json", "rewritten")

    assert run() == 0
    assert all(read(data, name) == "added" for name in added)

    (data / "designs/v1/kit/package-lock.json").unlink()
    assert run() == 0


def test_untouched_design_is_updated(source: Path, data: Path) -> None:
    assert run() == 0
    write(source, "styles/v1/STYLE.md", "newer style")
    assert run() == 0
    assert read(data, "designs/v1/DESIGN.md") == "newer style"


def test_file_gone_from_the_source(source: Path, data: Path) -> None:
    name = "designs/v1/kit/src/parts/shape.js"
    assert run() == 0
    (source / "_shared/v1/src/parts/shape.js").unlink()
    assert run() == 0
    assert read(data, name) == "shape"

    write(data, name, "owner")
    assert run() == 1
    assert run("v1", "--force") == 0
    assert read(data, name) == "owner"
    assert run() == 0


@pytest.mark.parametrize("record", [None, "not json", "[]", '{"DESIGN.md": 1}'])
def test_differing_file_without_a_record(
    record: str | None,
    source: Path,
    data: Path,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    write(data, "designs/v1/DESIGN.md", "owner")
    if record is not None:
        write(data, "designs/v1/.import.json", record)
    assert "designs/v1/DESIGN.md" in assert_refused(tmp_path, capsys)


@pytest.mark.parametrize("blocked", ["designs/v1/DESIGN.md/x", "designs/v1/kit/src"])
def test_something_in_the_way(
    blocked: str,
    source: Path,
    data: Path,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    write(data, blocked, "owner")
    assert "must go" in assert_refused(tmp_path, capsys, "v1", "--force")


def test_changed_sounds_are_kept(
    source: Path, data: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run() == 0
    write(data, "sfx/beep.wav", "owner beep")
    write(data, "sfx/own.wav", "own")
    write(source, ".claude/sfx/beep.wav", "new beep")
    write(source, ".claude/sfx/ui/click.wav", "new click")

    for args in (["v1"], ["v2"], ["v1", "--force"], ["v1"]):
        capsys.readouterr()
        assert run(*args) == 0
        output = capsys.readouterr().out
        assert "Kept, changed in DATA_DIR:\n  sfx/beep.wav\n" in output
        assert read(data, "sfx/beep.wav") == "owner beep"
        assert read(data, "sfx/own.wav") == "own"
        assert read(data, "sfx/ui/click.wav") == "new click"


@pytest.mark.parametrize("failing", range(1, 9))
def test_interrupted_import_can_be_repeated(
    failing: int, source: Path, data: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    replace = os.replace
    calls = 0

    def fail_once(temporary: Path, path: Path) -> None:
        nonlocal calls
        calls += 1
        if calls == failing:
            raise OSError(28, "No space left on device", str(path))
        replace(temporary, path)

    monkeypatch.setattr(os, "replace", fail_once)
    assert run() == 1
    assert not list(data.rglob("*.tmp"))
    for destination, origin in IMPORTED.items():
        if (data / destination).exists():
            assert (data / destination).read_bytes() == (source / origin).read_bytes()

    assert run() == 0
    for destination, origin in IMPORTED.items():
        assert (data / destination).read_bytes() == (source / origin).read_bytes()

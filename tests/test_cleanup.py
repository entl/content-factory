"""The cleanup of published episodes: what goes, what stays and what is recorded."""

import json
import logging
import re
import sys
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from functools import partial
from pathlib import Path

import psycopg
import pytest
from backup_fakes import Clock, write_files
from test_storage import add_episode, add_serial

from content_factory.background import Stopped
from content_factory.cleanup.cleaner import Cleaner, Report
from content_factory.cleanup.command import build_cleaner
from content_factory.cleanup.rules import INTERMEDIATE, Candidate, due_episodes
from content_factory.cleanup.schedule import ScheduledCleanup
from content_factory.cli import main
from content_factory.files import replace_file
from content_factory.locking import file_lock
from content_factory.settings import Secret
from content_factory.storage.postgres import open_store
from content_factory.storage.records import EpisodeStatus, NewPublication

# Long ago, so that the command, which takes the real time, finds it due too.
CONFIRMED = datetime(2020, 3, 1, 12, tzinfo=UTC)
WEEK = timedelta(days=7)

DELETED = (
    "out/silent-7.mp4",
    "out/final-12.mp4",
    "out/render-0123456789ab.mp4",
    "out/check/report.json",
    "out/check/report.txt",
    "out/check/frames/shot-01-1.jpg",
    "out/check/frames/shot-100-3.jpg",
    "run/silent-7.log",
    "run/final-12.log",
    "run/render-0123456789ab.log",
)
KEPT = (
    "out/episode.mp4",
    "script.md",
    "lines.json",
    "post.md",
    "bible-section.md",
    "sfx_cues.json",
    "src/scene.tsx",
    "public/voice.mp3",
    "run/state.json",
    "run/report.json",
    "run/report.txt",
    "run/render-progress.json",
    "run/sfx-plan.json",
    "run/approved-lines.json",
    "run/retake.json",
    "out/unknown.mp4",
    "out/render-0123.mp4",
    "out/silent-x.mp4",
    "out/check/unknown.json",
    "out/check/frames/shot-01-4.jpg",
    "run/unknown.log",
    "run/silent-7.log.bak",
)


def episode_folder(data: Path, slug: str, number: int = 1) -> Path:
    return data / "serials" / slug / "episodes" / f"ep-{number:02d}"


def make_episode(data: Path, slug: str) -> Path:
    folder = episode_folder(data, slug)
    write_files(folder, {name: name.encode() for name in (*DELETED, *KEPT)})
    return folder


def publish(
    database: Secret,
    slug: str,
    confirmations: tuple[datetime | None, ...] = (CONFIRMED,),
    status: EpisodeStatus = "published",
) -> None:
    with open_store(database) as store:
        episode = add_episode(store, add_serial(store, slug))
        store.episodes.change_status(episode.id, status)
        ids = [
            store.publications.record_draft(
                NewPublication(episode_id=episode.id, platform=f"platform-{index}")
            ).id
            for index in range(len(confirmations))
        ]
    with psycopg.connect(database.get_secret_value()) as connection:
        for number, time in zip(ids, confirmations, strict=True):
            connection.execute(
                "UPDATE publications SET published_at = %s WHERE id = %s",
                (time, number),
            )


def files_of(folder: Path) -> dict[str, bytes]:
    return {
        path.relative_to(folder).as_posix(): path.read_bytes()
        for path in folder.rglob("*")
        if path.is_file()
    }


def lines_of(data: Path) -> list[dict]:  # type: ignore[type-arg]
    record = data / "cleanup.jsonl"
    if not record.exists():
        return []
    return [json.loads(line) for line in record.read_text().splitlines()]


@pytest.fixture
def data(tmp_path: Path) -> Path:
    folder = tmp_path / "data"
    folder.mkdir()
    return folder


@pytest.fixture
def cleaner(database: Secret, data: Path) -> Callable[..., Cleaner]:
    def build(
        now: datetime = CONFIRMED + WEEK,
        checkpoint: Callable[[], None] = lambda: None,
    ) -> Cleaner:
        opened = partial(open_store, database)
        return build_cleaner(data, opened, lambda: now, checkpoint)

    return build


def test_nothing_goes_before_seven_days(
    database: Secret, data: Path, cleaner: Callable[..., Cleaner]
) -> None:
    folder = make_episode(data, "fox")
    publish(database, "fox")
    before = files_of(folder)

    cleaner(CONFIRMED + WEEK - timedelta(seconds=1)).clean()
    assert files_of(folder) == before

    cleaner(CONFIRMED + WEEK).clean()
    assert sorted(files_of(folder)) == sorted(KEPT)


@pytest.mark.parametrize(
    ("confirmations", "status"),
    [
        ((None,), "draft_sent"),
        ((None,), "published"),
        ((), "published"),
        ((CONFIRMED, None), "published"),
        ((CONFIRMED, CONFIRMED + timedelta(days=1)), "published"),
        ((CONFIRMED,), "production"),
        ((CONFIRMED,), "dropped"),
    ],
)
def test_episodes_that_are_not_due(
    database: Secret,
    data: Path,
    cleaner: Callable[..., Cleaner],
    confirmations: tuple[datetime | None, ...],
    status: EpisodeStatus,
) -> None:
    folder = make_episode(data, "fox")
    publish(database, "fox", confirmations, status)
    before = files_of(folder)
    cleaner().clean()
    assert files_of(folder) == before
    assert not lines_of(data)


def test_only_the_intermediate_files_of_that_episode_go(
    database: Secret, data: Path, cleaner: Callable[..., Cleaner]
) -> None:
    make_episode(data, "fox")
    other = episode_folder(data, "fox", 2)
    write_files(other, {name: b"other" for name in DELETED})
    write_files(
        data,
        {
            "designs/plain/out/silent-1.mp4": b"design",
            "sfx/beep.wav": b"sound",
            "voice/usage.jsonl": b"{}\n",
            "serials/fox/assets/fox.png": b"asset",
        },
    )
    publish(database, "fox")
    before = files_of(data)

    cleaner().clean()

    gone = {f"serials/fox/episodes/ep-01/{name}" for name in DELETED}
    after = files_of(data)
    del after["cleanup.jsonl"]
    after.pop("serials/.fox.lock")
    assert after == {name: held for name, held in before.items() if name not in gone}
    started, finished = lines_of(data)
    assert {each["path"] for each in started["files"]} == gone
    assert finished["deleted"] == started["files"]
    assert finished["failed"] == []
    assert started["time"] == (CONFIRMED + WEEK).isoformat()
    assert (started["event"], started["slug"], started["episode"]) == (
        "started",
        "fox",
        "ep-01",
    )
    assert finished["event"] == "finished"


@pytest.mark.parametrize(
    ("break_video", "reason"),
    [
        (Path.unlink, "out/episode.mp4 is missing"),
        (lambda video: video.write_bytes(b""), "out/episode.mp4 is empty"),
        (
            lambda video: (video.unlink(), video.mkdir()),
            "out/episode.mp4 is not a regular file",
        ),
    ],
)
def test_without_a_final_video_nothing_goes(
    database: Secret,
    data: Path,
    cleaner: Callable[..., Cleaner],
    break_video: Callable[[Path], object],
    reason: str,
) -> None:
    folder = make_episode(data, "fox")
    publish(database, "fox")
    break_video(folder / "out" / "episode.mp4")
    before = files_of(folder)

    report = cleaner().clean()

    assert files_of(folder) == before
    assert [left.reason for left in report.left_alone] == [reason]


def test_a_missing_folder_is_reported(
    database: Secret, cleaner: Callable[..., Cleaner]
) -> None:
    publish(database, "fox")
    (left,) = cleaner().clean().left_alone
    assert left.reason == "its folder does not exist"


def test_folders_that_the_database_does_not_tell_apart() -> None:
    def candidate(slug: str, number: int = 1) -> Candidate:
        return Candidate(slug, number, "published", (CONFIRMED,))

    due = due_episodes(
        [candidate("fox"), candidate("FOX"), candidate("owl")], CONFIRMED + WEEK
    )
    assert [bool(each.reason_to_leave) for each in due] == [True, True, False]
    for slug in ("..", ".", "", "a/b", "a\\b", "C:", "fox.", "fox "):
        (each,) = due_episodes([candidate(slug)], CONFIRMED + WEEK)
        assert each.reason_to_leave, slug


def link_folder(link: Path, target: Path) -> None:
    # A junction needs no administrator rights; a Windows symlink does.
    if sys.platform == "win32":
        import _winapi

        _winapi.CreateJunction(str(target), str(link))
    else:
        link.symlink_to(target, target_is_directory=True)


def replace_with_link(folder: Path, elsewhere: Path) -> None:
    # Windows refuses to rename a folder while anything, a virus scanner say,
    # has a file in it open. `replace_file` waits a moment for that to pass.
    replace_file(folder, elsewhere)
    link_folder(folder, elsewhere)


@pytest.mark.parametrize(
    ("linked", "still_cleaned"),
    [
        ("serials", ()),
        ("serials/fox", ()),
        ("serials/fox/episodes", ()),
        ("serials/fox/episodes/ep-01", ()),
        ("serials/fox/episodes/ep-01/out", ()),
        ("serials/fox/episodes/ep-01/out/check", ("out/silent-7.mp4",)),
        ("serials/fox/episodes/ep-01/out/check/frames", ("out/check/report.txt",)),
        ("serials/fox/episodes/ep-01/run", ("out/check/report.txt",)),
    ],
)
def test_no_link_is_followed(
    database: Secret,
    data: Path,
    tmp_path: Path,
    cleaner: Callable[..., Cleaner],
    linked: str,
    still_cleaned: tuple[str, ...],
) -> None:
    folder = make_episode(data, "fox")
    publish(database, "fox")
    elsewhere = tmp_path / "elsewhere"
    replace_with_link(data / linked, elsewhere)
    before = files_of(elsewhere)

    report = cleaner().clean()

    assert files_of(elsewhere) == before
    for name in still_cleaned:
        assert not (folder / name).exists()
    assert bool(report.left_alone) == (not still_cleaned)
    if not still_cleaned:
        assert not lines_of(data)


def test_a_linked_file_stays(
    database: Secret,
    data: Path,
    tmp_path: Path,
    cleaner: Callable[..., Cleaner],
) -> None:
    folder = make_episode(data, "fox")
    publish(database, "fox")
    target = tmp_path / "target.mp4"
    target.write_bytes(b"mine")
    linked = folder / "out" / "silent-99.mp4"
    try:
        linked.symlink_to(target)
    except OSError:
        pytest.skip("needs symlink rights")

    cleaner().clean()

    assert linked.is_symlink()
    assert target.read_bytes() == b"mine"


@pytest.mark.parametrize(
    "linked", ["serials/fox/episodes/ep-01", "serials/fox/episodes/ep-01/out/check"]
)
def test_a_folder_replaced_after_the_listing(
    database: Secret,
    data: Path,
    tmp_path: Path,
    cleaner: Callable[..., Cleaner],
    linked: str,
) -> None:
    make_episode(data, "fox")
    publish(database, "fox")
    elsewhere = tmp_path / "elsewhere"

    def swap() -> None:
        # The `started` line says that the list has been made.
        if lines_of(data) and not elsewhere.exists():
            replace_with_link(data / linked, elsewhere)
            kept.update(files_of(elsewhere))

    kept: dict[str, bytes] = {}
    report = cleaner(checkpoint=swap).clean()

    assert kept and files_of(elsewhere) == kept
    assert any("is a link" in failed.reason for failed in report.failed)


def test_a_file_that_cannot_be_deleted(
    database: Secret,
    data: Path,
    cleaner: Callable[..., Cleaner],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fox = make_episode(data, "fox")
    owl = make_episode(data, "owl")
    publish(database, "fox")
    publish(database, "owl")
    unlink = Path.unlink
    stuck = fox / "out" / "silent-7.mp4"

    def refuse(path: Path, missing_ok: bool = False) -> None:
        if path == stuck:
            raise PermissionError(13, "the file is open")
        unlink(path, missing_ok)

    monkeypatch.setattr(Path, "unlink", refuse)
    cleaner().clean()

    assert sorted(files_of(fox)) == sorted((*KEPT, "out/silent-7.mp4"))
    assert sorted(files_of(owl)) == sorted(KEPT)
    finished = lines_of(data)[1]
    assert finished["failed"] == [
        {
            "path": "serials/fox/episodes/ep-01/out/silent-7.mp4",
            "reason": "the file is open",
        }
    ]

    monkeypatch.undo()
    cleaner().clean()
    assert sorted(files_of(fox)) == sorted(KEPT)


def test_a_run_broken_off_goes_on_later(
    database: Secret, data: Path, cleaner: Callable[..., Cleaner]
) -> None:
    folder = make_episode(data, "fox")
    publish(database, "fox")
    calls = 0

    def stop_after_some() -> None:
        nonlocal calls
        calls += 1
        if calls > 4:  # before the episode, then before each file
            raise Stopped

    with pytest.raises(Stopped):
        cleaner(checkpoint=stop_after_some).clean()
    _, finished = lines_of(data)
    assert len(finished["deleted"]) == 3
    assert len(files_of(folder)) == len(KEPT) + len(DELETED) - 3

    cleaner().clean()
    assert sorted(files_of(folder)) == sorted(KEPT)
    assert len(lines_of(data)) == 4

    cleaner().clean()
    assert len(lines_of(data)) == 4


def test_a_locked_serial_waits(
    database: Secret, data: Path, cleaner: Callable[..., Cleaner]
) -> None:
    fox = make_episode(data, "fox")
    owl = make_episode(data, "owl")
    publish(database, "fox")
    publish(database, "owl")
    before = files_of(fox)

    with file_lock(data / "serials" / ".fox.lock"):
        report = cleaner().clean()

    assert files_of(fox) == before
    assert sorted(files_of(owl)) == sorted(KEPT)
    assert [left.episode.slug for left in report.left_alone] == ["fox"]


def test_without_a_record_nothing_goes(
    database: Secret, data: Path, cleaner: Callable[..., Cleaner]
) -> None:
    folder = make_episode(data, "fox")
    publish(database, "fox")
    (data / "cleanup.jsonl").mkdir()
    before = files_of(folder)

    (left,) = cleaner().clean().left_alone

    assert files_of(folder) == before
    assert left.reason.startswith("the cleanup record cannot be written")


def test_a_linked_record_is_not_written(
    database: Secret,
    data: Path,
    tmp_path: Path,
    cleaner: Callable[..., Cleaner],
) -> None:
    folder = make_episode(data, "fox")
    publish(database, "fox")
    target = tmp_path / "target"
    target.mkdir()
    link_folder(data / "cleanup.jsonl", target)
    before = files_of(folder)

    (left,) = cleaner().clean().left_alone

    assert files_of(folder) == before
    assert left.reason.endswith("cleanup.jsonl is a link")
    assert not list(target.iterdir())


def test_a_half_written_line_is_left_on_its_own(
    database: Secret, data: Path, cleaner: Callable[..., Cleaner]
) -> None:
    make_episode(data, "fox")
    publish(database, "fox")
    (data / "cleanup.jsonl").write_bytes(b'{"event": "sta')

    cleaner().clean()

    half, *entries = (data / "cleanup.jsonl").read_text().splitlines()
    assert half == '{"event": "sta'
    assert [json.loads(line)["event"] for line in entries] == ["started", "finished"]


def test_an_unreadable_database_deletes_nothing(data: Path) -> None:
    folder = make_episode(data, "fox")
    before = files_of(folder)

    def unreachable():  # type: ignore[no-untyped-def]
        raise OSError("no database")

    built = build_cleaner(data, unreachable, lambda: CONFIRMED + WEEK, lambda: None)
    with pytest.raises(OSError, match="no database"):
        built.clean()
    assert files_of(folder) == before


def test_preview_lists_what_is_then_deleted(
    database: Secret,
    data: Path,
    cleaner: Callable[..., Cleaner],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("DATA_DIR", str(data))
    monkeypatch.setenv("DATABASE_URL", database.get_secret_value())
    make_episode(data, "fox")
    make_episode(data, "owl")
    (episode_folder(data, "owl") / "out" / "episode.mp4").unlink()
    publish(database, "fox")
    publish(database, "owl")

    def snapshot() -> dict[str, tuple[int, bytes | None]]:
        return {
            str(path): (
                path.stat().st_mtime_ns,
                path.read_bytes() if path.is_file() else None,
            )
            for path in data.rglob("*")
        }

    before = snapshot()
    assert main(["cleanup-preview"]) == 0
    assert snapshot() == before
    shown = capsys.readouterr().out
    assert "fox ep-01, confirmed 2020-03-01 12:00:00 UTC" in shown
    assert "owl ep-01: out/episode.mp4 is missing" in shown
    listed = {
        path: int(size) for path, size in re.findall(r"  (\S+)  (\d+) bytes", shown)
    }
    total = sum(listed.values())
    assert f"Would delete {len(DELETED)} files, {total} bytes in total." in shown

    cleaner().clean()
    deleted = {each["path"]: each["size"] for each in lines_of(data)[1]["deleted"]}
    assert deleted == listed

    assert main(["cleanup-preview"]) == 0
    assert "Nothing would be deleted." in capsys.readouterr().out


def test_preview_without_a_database(
    data: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("DATA_DIR", str(data))
    monkeypatch.setenv("DATABASE_URL", "postgresql://a:b@127.0.0.1:1/c")
    assert main(["cleanup-preview"]) == 1
    assert capsys.readouterr().err.startswith("error: ")


def test_when_the_cleanup_runs(caplog: pytest.LogCaptureFixture) -> None:
    clock = Clock()
    runs = []
    broken = False

    def clean() -> Report:
        runs.append(clock.now)
        if broken:
            raise OSError("no database")
        return Report()

    schedule = ScheduledCleanup(clean, clock)
    schedule.run()
    assert len(runs) == 1
    clock.advance(hours=23, minutes=59)
    schedule.run()
    assert len(runs) == 1
    clock.advance(minutes=1)
    broken = True
    with caplog.at_level(logging.WARNING):
        schedule.run()
    assert len(runs) == 2
    assert "the cleanup failed" in caplog.text
    clock.advance(minutes=59)
    schedule.run()
    assert len(runs) == 2
    clock.advance(minutes=1)
    broken = False
    schedule.run()
    assert len(runs) == 3
    clock.advance(hours=1)
    schedule.run()
    assert len(runs) == 3


def test_the_names_the_factory_gives_its_renders_match() -> None:
    patterns = {kind.folder: kind.name for kind in INTERMEDIATE}
    for name in (f"silent-{123}", f"final-{1}", f"render-{uuid.uuid4().hex[:12]}"):
        assert patterns[("out",)].fullmatch(f"{name}.mp4")
        assert patterns[("run",)].fullmatch(f"{name}.log")


def test_the_documented_list_is_the_one_in_the_code() -> None:
    text = (Path(__file__).parents[1] / "docs" / "cleanup.md").read_text("utf-8")
    section = text.split("## What is deleted")[1].split("\n## ")[0]
    documented = re.findall(r"^\| `([^`]+)` \|", section, re.MULTILINE)
    assert sorted(documented) == sorted(
        name for kind in INTERMEDIATE for name in kind.shown
    )

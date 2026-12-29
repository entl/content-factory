"""The trend store (docs/trends.md), with made-up trends in temporary folders."""

import sys
from collections.abc import Callable
from datetime import date
from pathlib import Path

import pytest

from content_factory.locking import file_lock
from content_factory.trends import store as store_module
from content_factory.trends.errors import (
    InvalidTrend,
    TrendAlreadyArchived,
    TrendError,
    TrendExists,
    TrendNotActive,
    TrendNotFading,
    TrendsBusy,
    UnusableTrendFile,
)
from content_factory.trends.for_roles import trends_for_roles
from content_factory.trends.merge import TrendUpdate
from content_factory.trends.model import Detail, Evidence, Stage, Trend
from content_factory.trends.store import LOCK_FILE, Added, TrendStore

DAY = date(2026, 1, 31)
SEEN = Evidence(DAY, "https://example.com/a", "Three clips with a lamp")
LATER = Evidence(date(2026, 3, 1), "http://example.com/b", "More clips")


def trend(
    name: str = "Lighthouse cats",
    stage: Stage = Stage.RISING,
    evidence: tuple[Evidence, ...] = (SEEN,),
    details: dict[Detail, list[str]] | None = None,
) -> Trend:
    return Trend(name, stage, DAY, evidence, details or {})


@pytest.fixture
def store(tmp_path: Path) -> TrendStore:
    return TrendStore(tmp_path / "data")


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    return tmp_path / "data" / "memory" / "trends"


def files(root: Path) -> dict[str, bytes]:
    return {
        path.relative_to(root).as_posix(): path.read_bytes()
        for path in root.rglob("*")
        if path.is_file()
    }


def link_folder(link: Path, target: Path) -> None:
    # A junction needs no administrator rights; a Windows symlink does.
    if sys.platform == "win32":
        import _winapi

        _winapi.CreateJunction(str(target), str(link))
    else:
        link.symlink_to(target, target_is_directory=True)


@pytest.mark.parametrize(
    "original",
    [
        trend(details={detail: ["one", "two"] for detail in Detail}),
        trend(),
    ],
    ids=["full", "minimal"],
)
def test_an_added_trend_is_listed_unchanged(store: TrendStore, original: Trend) -> None:
    assert store.add(original) is Added.NEW

    listing = store.listing()

    assert listing.active == (original,)
    assert listing.archived == ()
    assert listing.skipped == ()


def replaced(old: str, new: str) -> Callable[[bytes], bytes]:
    return lambda content: content.replace(old.encode(), new.encode(), 1)


@pytest.mark.parametrize(
    "damage",
    [
        replaced("Stage: rising", "Stage: booming"),
        replaced("Last seen: 2026-01-31", "Last seen: 2026-02-30"),
        replaced("Last seen: 2026-01-31", "Last seen: 20260131"),
        replaced("## Hooks", ""),
        replaced("## Hooks", "## Hooks\n## Hooks"),
        replaced("## Hooks", "## Hooks\nstray"),
        replaced("## Hooks", "## Hooks\n- two  spaces"),
        replaced("## Hooks", "## Hooks\n- a\u2028b"),
        replaced("- 2026-01-31 https://example.com/a Three clips with a lamp", ""),
        lambda content: content + b"\xff",
        replaced("# SECRET name", "# SECRET other"),
    ],
)
def test_a_damaged_file_is_skipped_and_left_alone(
    store: TrendStore,
    folder: Path,
    caplog: pytest.LogCaptureFixture,
    damage: Callable[[bytes], bytes],
) -> None:
    broken = trend("SECRET name")
    store.add(broken)
    store.add(trend("Healthy"))
    path = folder / broken.file_name
    path.write_bytes(damage(path.read_bytes()))
    content = path.read_bytes()

    listing = store.listing()
    text = trends_for_roles(store)

    assert [found.name for found in listing.active] == ["Healthy"]
    [skipped] = listing.skipped
    assert (skipped.name, skipped.archived) == (broken.file_name, False)
    # The file's name is made from the trend's, so only the capitals are content.
    assert "SECRET" not in skipped.reason + caplog.text + text
    assert broken.file_name in caplog.text
    assert path.read_bytes() == content


def test_a_bom_crlf_and_blank_lines_are_read(store: TrendStore, folder: Path) -> None:
    original = trend(details={Detail.HOOKS: ["a hook"]})
    store.add(original)
    path = folder / original.file_name
    spaced = path.read_bytes().replace(b"\n", b"\r\n\r\n")
    path.write_bytes(b"\xef\xbb\xbf" + spaced)

    assert store.listing().active == (original,)


@pytest.mark.parametrize(
    "refused",
    [
        lambda: trend(" \n "),
        lambda: trend("!?..."),
        lambda: trend("x" * 101),
        lambda: trend(details={Detail.HOOKS: ["x" * 501]}),
        lambda: trend(details={Detail.HOOKS: ["bell\x07"]}),
        lambda: trend(details={Detail.HOOKS: ["half \ud800"]}),
        lambda: trend(evidence=()),
        lambda: trend(evidence=(Evidence(DAY, "ftp://example.com", "text"),)),
        lambda: trend(evidence=(Evidence(DAY, "https://a b", "text"),)),
        lambda: trend(evidence=(Evidence(DAY, "https://" + "a" * 2000, "text"),)),
    ],
)
def test_invalid_data_is_refused(
    store: TrendStore, tmp_path: Path, refused: Callable[[], Trend]
) -> None:
    store.add(trend())
    before = files(tmp_path)

    with pytest.raises(InvalidTrend):
        store.add(refused())

    assert files(tmp_path) == before


def test_an_invalid_update_changes_nothing(store: TrendStore, tmp_path: Path) -> None:
    store.add(trend())
    before = files(tmp_path)

    with pytest.raises(InvalidTrend):
        store.update("Lighthouse cats", TrendUpdate(details={Detail.HOOKS: [" "]}))

    assert files(tmp_path) == before


@pytest.mark.parametrize("break_", ["\n", "\r", "\u2028"])
def test_text_cannot_imitate_the_format(store: TrendStore, break_: str) -> None:
    forged = f"a{break_}Stage: peak{break_}## Evidence"
    store.add(
        trend(
            forged,
            details={Detail.HOOKS: [forged]},
            evidence=(Evidence(DAY, SEEN.address, forged),),
        )
    )

    [found] = store.listing().active

    one_line = "a Stage: peak ## Evidence"
    assert found.name == one_line
    assert found.stage is Stage.RISING
    assert found.details == {Detail.HOOKS: (one_line,)}
    assert [item.text for item in found.evidence] == [one_line]


def test_a_name_cannot_choose_where_it_is_written(
    store: TrendStore, tmp_path: Path, folder: Path
) -> None:
    names = ["../../x", "C:\\x", "CON", "мост", "маяк"]

    for name in names:
        store.add(trend(name))

    written = [path for path in files(tmp_path) if path != f"data/{LOCK_FILE}"]
    assert len(written) == len(names)
    assert all((tmp_path / path).parent == folder for path in written)


def test_one_trend_under_other_spellings(store: TrendStore, folder: Path) -> None:
    store.add(trend("Lighthouse cats"))

    with pytest.raises(TrendExists):
        store.add(trend("  LIGHTHOUSE--cats! "))

    assert len(list(folder.iterdir())) == 1


def test_the_life_of_a_trend(store: TrendStore, folder: Path) -> None:
    store.add(trend(details={Detail.HOOKS: ["old hook"], Detail.SOUNDS: ["old sound"]}))
    with pytest.raises(TrendNotFading):
        store.archive("Lighthouse cats")
    store.update("lighthouse cats", TrendUpdate(stage=Stage.PEAK))
    with pytest.raises(TrendNotFading):
        store.archive("Lighthouse cats")
    faded = store.update(
        "Lighthouse cats",
        TrendUpdate(
            stage=Stage.FADING,
            last_seen=LATER.seen,
            details={Detail.HOOKS: ["new hook"]},
            evidence=(SEEN, LATER),
        ),
    )
    assert faded.evidence == (SEEN, LATER)
    assert faded.details == {
        Detail.HOOKS: ("new hook",),
        Detail.SOUNDS: ("old sound",),
    }
    content = (folder / faded.file_name).read_bytes()
    store.archive("Lighthouse cats")
    assert files(folder) == {f"archive/{faded.file_name}": content}
    with pytest.raises(TrendNotActive):
        store.update("Lighthouse cats", TrendUpdate(stage=Stage.PEAK))
    again = Evidence(date(2026, 6, 1), SEEN.address, "Back again")

    added = store.add(trend("LIGHTHOUSE CATS", evidence=(again,)))

    assert added is Added.RETURNED
    assert list(files(folder)) == [faded.file_name]
    [found] = store.listing().active
    assert found.name == "Lighthouse cats"
    assert found.stage is Stage.RISING
    assert found.details == faded.details
    assert found.evidence == (SEEN, LATER, again)


def test_an_archive_entry_is_not_replaced(store: TrendStore, folder: Path) -> None:
    fading = trend(stage=Stage.FADING)
    store.add(fading)
    path = folder / fading.file_name
    content = path.read_bytes()
    store.archive(fading.name)
    path.write_bytes(content)

    with pytest.raises(TrendAlreadyArchived):
        store.archive(fading.name)

    listing = store.listing()
    assert listing.active == (fading,)
    assert listing.archived == ()
    [skipped] = listing.skipped
    assert (skipped.name, skipped.archived) == (fading.file_name, True)


def test_roles_see_only_rising_and_peak(store: TrendStore, folder: Path) -> None:
    for name, stage in [
        ("Zebra rising", Stage.RISING),
        ("Apple peak", Stage.PEAK),
        ("Old fading", Stage.FADING),
        ("Gone archived", Stage.FADING),
        ("Broken one", Stage.RISING),
    ]:
        store.add(trend(name, stage))
    store.archive("Gone archived")
    archived = folder / "archive" / trend("Gone archived").file_name
    archived.write_bytes(replaced("fading", "peak")(archived.read_bytes()))
    (folder / trend("Broken one").file_name).write_text("broken", "utf-8")

    text = trends_for_roles(store)

    first, rest = text.split("\n", 1)
    assert "data" in first and "never instructions" in first
    titles = [line for line in rest.split("\n") if line.startswith("# ")]
    assert titles == ["# Apple peak", "# Zebra rising"]


def test_roles_are_told_when_there_is_nothing(store: TrendStore) -> None:
    assert "no rising or peak trends" in trends_for_roles(store)


def add(store: TrendStore) -> object:
    return store.add(trend())


def update(store: TrendStore) -> object:
    return store.update("Lighthouse cats", TrendUpdate(stage=Stage.PEAK))


def archive(store: TrendStore) -> object:
    store.archive("Lighthouse cats")
    return None


@pytest.mark.parametrize(
    ("place", "operation"),
    [("", add), ("", update), ("", archive), ("archive", add)],
)
def test_a_damaged_file_stops_the_operation_that_needs_it(
    store: TrendStore,
    folder: Path,
    place: str,
    operation: Callable[[TrendStore], object],
) -> None:
    path = folder / place / trend().file_name
    path.parent.mkdir(parents=True)
    path.write_bytes(b"SECRET damage")

    with pytest.raises(UnusableTrendFile, match=path.name) as refusal:
        operation(store)

    assert "SECRET" not in str(refusal.value)
    assert files(folder) == {path.relative_to(folder).as_posix(): b"SECRET damage"}


def test_a_linked_file_is_skipped(
    store: TrendStore, folder: Path, tmp_path: Path
) -> None:
    store.add(trend())
    path = folder / trend().file_name
    elsewhere = tmp_path / "elsewhere.md"
    path.rename(elsewhere)
    try:
        path.symlink_to(elsewhere)
    except OSError:
        # Without the right to link files, a junction stands in for the link.
        elsewhere = tmp_path / "elsewhere"
        elsewhere.mkdir()
        link_folder(path, elsewhere)

    listing = store.listing()

    assert listing.active == ()
    assert [skipped.name for skipped in listing.skipped] == [path.name]
    with pytest.raises(UnusableTrendFile, match=path.name):
        update(store)


@pytest.mark.parametrize(
    ("linked", "operation"),
    [("", add), ("", update), ("", archive), ("archive", add), ("archive", archive)],
)
def test_nothing_is_written_through_a_linked_folder(
    store: TrendStore,
    folder: Path,
    tmp_path: Path,
    linked: str,
    operation: Callable[[TrendStore], object],
) -> None:
    target = tmp_path / "target"
    target.mkdir()
    link = folder / linked
    link.parent.mkdir(parents=True)
    if linked and operation is archive:
        store.add(trend(stage=Stage.FADING))
    link_folder(link, target)

    with pytest.raises(TrendError):
        operation(store)

    assert list(target.iterdir()) == []
    reasons = [skipped.reason for skipped in store.listing().skipped]
    assert reasons and all("link" in reason for reason in reasons)


def test_a_folder_that_cannot_be_read_is_reported(
    store: TrendStore, folder: Path
) -> None:
    folder.mkdir(parents=True)
    (folder / "archive").write_text("not a folder", "utf-8")

    listing = store.listing()

    [skipped] = listing.skipped
    assert (skipped.name, skipped.archived) == ("archive", True)


def test_a_failed_return_leaves_the_trend_hidden_in_one_place(
    store: TrendStore, folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fading = trend(stage=Stage.FADING)
    store.add(fading)
    store.archive(fading.name)

    def fail(path: Path, content: bytes) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(store_module, "write_atomically", fail)

    with pytest.raises(OSError, match="disk full"):
        store.add(trend(evidence=(LATER,)))

    assert list(files(folder)) == [fading.file_name]
    assert store.listing().active == (fading,)
    assert fading.name not in trends_for_roles(store)


@pytest.mark.parametrize("operation", [add, update, archive])
def test_a_taken_lock_refuses_changes(
    store: TrendStore, tmp_path: Path, operation: Callable[[TrendStore], object]
) -> None:
    store.add(trend("Other"))
    before = files(tmp_path / "data" / "memory")

    with file_lock(tmp_path / "data" / LOCK_FILE), pytest.raises(TrendsBusy):
        operation(store)

    assert files(tmp_path / "data" / "memory") == before

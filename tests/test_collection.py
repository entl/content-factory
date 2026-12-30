"""The daily collection: when it runs, what is saved, removed and requested."""

import json
import logging
import os
import sys
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from backup_fakes import Clock, write_files
from collection_fakes import FakeConnection, FakeFetch, FakeSource, item

from content_factory.background import Stopped
from content_factory.collection import google_trends, hacker_news, rules, youtube
from content_factory.collection.command import sources
from content_factory.collection.fetch import ANSWER_LIMIT, HttpsHost
from content_factory.collection.items import Item
from content_factory.collection.ports import Source, SourceError
from content_factory.collection.schedule import ScheduledCollection
from content_factory.collection.status import (
    CollectionStatus,
    SourceState,
    SourceStatus,
)
from content_factory.collection.store import DiskCollectionStore
from content_factory.settings import Secret

FIXTURES = Path(__file__).parent / "fixtures" / "collection"
KEY = "made-up-youtube-key-4711"


def fixture(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


def scheduled(data: Path, clock: Clock, *collected: Source) -> ScheduledCollection:
    return ScheduledCollection(
        collected, DiskCollectionStore(data), clock, lambda: None
    )


def saved(data: Path, source: str) -> list[dict[str, Any]]:
    """The collections of a source, oldest first."""
    return [
        json.loads(path.read_text("utf-8"))
        for path in sorted((data / "collected" / source).glob("*.json"))
    ]


def test_collects_once_a_day_and_once_after_any_pause(tmp_path: Path) -> None:
    clock, source = Clock(), FakeSource("one")
    check = scheduled(tmp_path, clock, source)
    check.run()
    for hours in (1, 22.9):
        clock.advance(hours=hours)
        check.run()
    assert source.calls == 1
    clock.advance(hours=0.1)
    check.run()
    assert source.calls == 2

    clock.advance(days=5)
    check.run()
    check.run()
    assert len(saved(tmp_path, "one")) == 3

    restarted = scheduled(tmp_path, clock, source)
    clock.advance(hours=23)
    restarted.run()
    assert source.calls == 3
    clock.advance(hours=1)
    restarted.run()
    restarted.run()
    assert source.calls == 4


def test_a_collection_from_the_future_does_not_delay_the_next(tmp_path: Path) -> None:
    clock, source = Clock(), FakeSource("one")
    later = rules.collection_name(clock.now + timedelta(days=3))
    write_files(tmp_path, {f"collected/one/{later}": b"{}"})
    scheduled(tmp_path, clock, source).run()
    assert source.calls == 1


@pytest.mark.parametrize("failure", [OSError("secret text"), None], ids=["any", "said"])
def test_a_failing_source_is_tried_again_and_stops_no_other(
    failure: Exception | None, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    clock = Clock()
    first, broken, last = (FakeSource(name) for name in ("first", "broken", "last"))
    fetch = FakeFetch({})  # answers `null`, which is no feed
    broken.failure = failure
    middle: Source = broken if failure else google_trends.GoogleTrends(fetch)
    check = scheduled(tmp_path, clock, first, middle, last)
    check.run()
    assert [len(saved(tmp_path, name)) for name in ("first", "last")] == [1, 1]
    assert f"the collection from {middle.name} failed" in caplog.text
    assert "secret text" not in caplog.text
    clock.advance(minutes=59)
    check.run()
    assert (broken.calls if failure else len(fetch.asked)) == 1
    clock.advance(minutes=1)
    check.run()
    assert (broken.calls if failure else len(fetch.asked)) == 2
    assert (first.calls, last.calls) == (1, 1)


def test_a_source_without_its_setting_is_skipped_and_named_once(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)
    fetch = FakeFetch({})
    other = FakeSource("other")
    check = scheduled(tmp_path, Clock(), youtube.YouTube(fetch, None), other)
    for _ in range(3):
        check.run()
    assert fetch.asked == []
    assert len(saved(tmp_path, "other")) == 1
    said = "youtube is not collected: YOUTUBE_API_KEY is not set"
    assert caplog.text.count(said) == 1
    assert "collected 0 items from other" in caplog.text


def test_growth_since_the_previous_collection(tmp_path: Path) -> None:
    clock = Clock()
    shown = FakeSource("shown", [item("a", score=100)])
    hidden = FakeSource("hidden", [item("a", views=100)], shows_growth=False)
    check = scheduled(tmp_path, clock, shown, hidden)
    check.run()
    shown.items = [item("a", score=150, comments=2), item("new", score=5)]
    hidden.items = [item("a", views=150)]
    clock.advance(hours=24)
    check.run()

    first, second = saved(tmp_path, "shown")
    old, new = second["items"]
    assert old["growth"] == {
        "score": {"previous": 100, "since": first["collected_at"], "change": 50}
    }
    assert "growth" not in new
    assert "growth" not in json.dumps(saved(tmp_path, "hidden"))


def test_an_unusable_previous_file_counts_as_none(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    clock, source = Clock(), FakeSource("one", [item("a", score=1)])
    name = rules.collection_name(clock.now - timedelta(days=2))
    write_files(tmp_path, {f"collected/one/{name}": b'{"version": 1, "items": 5}'})
    scheduled(tmp_path, clock, source).run()
    assert "cannot be used" in caplog.text
    assert "growth" not in saved(tmp_path, "one")[-1]["items"][0]


def test_old_collections_are_deleted_and_nothing_else(tmp_path: Path) -> None:
    clock = Clock()
    old = rules.collection_name(clock.now - timedelta(days=28, seconds=1))
    new = rules.collection_name(clock.now - timedelta(days=28) + timedelta(minutes=1))
    data = tmp_path / "data"
    gone = [
        f"collected/skipped/{old}",
        f"collected/failing/{old}",
        f"collected/removed-source/{old}",
        f"collected/removed-source/.{'0' * 32}.tmp",
    ]
    kept = [
        f"collected/skipped/{new}",
        "collected/skipped/notes.json",
        f"collected/{old}",
        f"collected/skipped/folder.json/{old}",
        f"elsewhere/{old}",
    ]
    write_files(data, {name: b"{}" for name in (*gone, *kept)})
    (data / "collected" / "failing" / old.replace("Z", "0Z")).mkdir()
    linked = tmp_path / "outside"
    write_files(linked, {old: b"{}"})
    _link_folder(linked, data / "collected" / "linked")
    failing = FakeSource("failing")
    failing.failure = OSError()

    scheduled(data, clock, FakeSource("skipped", setting="SOME_KEY"), failing).run()

    assert [name for name in gone if (data / name).exists()] == []
    assert [name for name in kept if not (data / name).exists()] == []
    assert (linked / old).exists()


def _link_folder(target: Path, link: Path) -> None:
    if sys.platform == "win32":
        import _winapi

        _winapi.CreateJunction(str(target), str(link))
    else:
        link.symlink_to(target)


def test_a_file_that_cannot_be_deleted_is_logged_and_stops_nothing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    clock, source = Clock(), FakeSource("one")
    old = rules.collection_name(clock.now - timedelta(days=30))
    write_files(tmp_path, {f"collected/one/{old}": b"{}"})

    def refuse(self: Path, missing_ok: bool = False) -> None:
        if self.name == old:
            raise PermissionError
        os.unlink(self)

    monkeypatch.setattr(Path, "unlink", refuse)
    scheduled(tmp_path, clock, source).run()
    assert f"one/{old}: PermissionError" in caplog.text
    assert source.calls == 1


def test_a_stop_saves_nothing(tmp_path: Path) -> None:
    stopped = False

    def checkpoint() -> None:
        if stopped:
            raise Stopped

    class StoppedDuringRequest(FakeSource):
        def collect(self, previous: object, checkpoint: object) -> list[Item]:
            nonlocal stopped
            stopped = True
            return []

    check = ScheduledCollection(
        [StoppedDuringRequest("one")],
        DiskCollectionStore(tmp_path),
        Clock(),
        checkpoint,
    )
    with pytest.raises(Stopped):
        check.run()
    assert not (tmp_path / "collected").exists()


def test_strangers_text_reaches_neither_the_path_nor_a_link(tmp_path: Path) -> None:
    story = {
        "title": "../../etc\x00\r\n\ud800" + "x" * 600,
        "url": "javascript:alert(1)",
    }
    fetch = FakeFetch(
        {
            "/v0/topstories.json": b"[7]",
            "/v0/item/7.json": json.dumps(story).encode(),
        }
    )
    news = hacker_news.HackerNews(fetch, lambda _: None)
    scheduled(tmp_path, Clock(), news).run()

    (path,) = (file for file in tmp_path.rglob("*") if file.is_file())
    assert path.parent == tmp_path / "collected" / "hacker-news"
    assert rules.collected_at(path.name)
    (kept,) = saved(tmp_path, "hacker-news")[0]["items"]
    assert kept["title"] == ("../../etc" + "x" * 600)[:500]
    assert kept["link"] is None


@pytest.mark.parametrize(
    "link", ["ftp://example.com/a", "https://example.com/" + "a" * 2000, "https://[x"]
)
def test_links_that_are_not_kept(link: str) -> None:
    assert Item("a", "a", link, None, {}).link is None


def test_hacker_news_items() -> None:
    story = fixture("hacker-news-story.json")
    ask = {"title": "Ask: why?", "score": 3, "time": 1893456000}
    fetch = FakeFetch(
        {
            "/v0/topstories.json": b"[101, 102, 103, 104, 105, 106]",
            "/v0/item/101.json": story,
            "/v0/item/102.json": b'{"deleted": true}',
            "/v0/item/103.json": b'{"dead": true, "title": "dead"}',
            # 104 is missing: its answer is `null`.
            "/v0/item/105.json": b'{"title": 5}',
            "/v0/item/106.json": json.dumps(ask).encode(),
        }
    )
    pauses: list[float] = []
    first, second = hacker_news.HackerNews(fetch, pauses.append).collect(
        None, lambda: None
    )
    assert (first.id, first.title) == ("101", "A made-up fox learns to program")
    assert first.link == "https://example.com/fox"
    assert first.figures == {"score": 100, "comments": 12}
    assert first.published_at and first.published_at.year == 2030
    assert second.link == "https://news.ycombinator.com/item?id=106"
    assert second.figures == {"score": 3}
    assert pauses == [0.1] * 6


def test_hacker_news_follows_a_story_that_left_the_top_for_one_collection(
    tmp_path: Path,
) -> None:
    def top(first: int) -> bytes:
        return json.dumps(list(range(first, first + 500))).encode()

    story = fixture("hacker-news-story.json")
    fetch = FakeFetch(
        {f"/v0/item/{number}.json": story for number in range(1, 1000)}
        | {"/v0/topstories.json": top(1)}
    )
    clock = Clock()
    news = hacker_news.HackerNews(fetch, lambda _: None)
    check = scheduled(tmp_path, clock, news)

    def collect(first: int) -> set[str]:
        fetch.answers["/v0/topstories.json"] = top(first)
        fetch.asked.clear()
        clock.advance(days=1)
        check.run()
        return set(fetch.paths[1:])

    assert len(collect(1)) == 100
    asked = collect(201)
    assert len(fetch.asked) == 201
    assert "/v0/item/1.json" in asked
    followed = saved(tmp_path, "hacker-news")[-1]["items"][100]
    assert followed["followed"] is True
    assert followed["growth"]["score"]["change"] == 0
    asked = collect(401)
    assert "/v0/item/201.json" in asked
    assert "/v0/item/1.json" not in asked
    assert len(fetch.asked) == 201


def test_google_trends_items() -> None:
    fetch = FakeFetch({"/trending/rss?geo=US": fixture("google-trends.xml")})
    (trend,) = google_trends.GoogleTrends(fetch).collect(None, lambda: None)
    assert trend.id == "made-up fox parade"
    assert trend.title == "Made-Up  Fox Parade"
    assert trend.figures == {"traffic_lower_bound": 1000}
    assert trend.published_at and trend.published_at.hour == 4
    (headline,) = trend.headlines
    assert (headline.source, headline.link) == (
        "Invented Gazette",
        "https://example.com/parade",
    )


def test_youtube_items_and_key(tmp_path: Path) -> None:
    fetch = FakeFetch({youtube.PATH: fixture("youtube.json")})
    scheduled(tmp_path, Clock(), youtube.YouTube(fetch, Secret(KEY))).run()

    ((path, headers),) = fetch.asked
    assert headers == {"X-Goog-Api-Key": KEY}
    assert KEY not in path
    (content,) = saved(tmp_path, "youtube")
    (video,) = content["items"]
    assert video["id"] == "madeUpVid_1"
    assert video["figures"] == {"views": 150, "comments": 3}
    assert video["link"] == "https://www.youtube.com/watch?v=madeUpVid_1"
    assert "Never stored" not in json.dumps(content)


@pytest.mark.parametrize(
    "connection",
    [
        FakeConnection(KEY.encode(), status=403),
        FakeConnection(status=302),
        FakeConnection(b"x" * (ANSWER_LIMIT + 1)),
        FakeConnection(b"{}", length="10"),
        FakeConnection(f"not JSON, {KEY}".encode()),
        FakeConnection(json.dumps({"error": KEY}).encode()),
    ],
    ids=["error", "redirect", "oversized", "cut-off", "malformed", "shape"],
)
def test_a_bad_answer_saves_nothing_and_never_shows_the_key(
    connection: FakeConnection, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    fetch = HttpsHost(youtube.HOST, connection)  # type: ignore[arg-type]
    scheduled(tmp_path, Clock(), youtube.YouTube(fetch, Secret(KEY))).run()
    assert "the collection from youtube failed" in caplog.text
    assert KEY not in caplog.text
    assert not (tmp_path / "collected").exists()
    ((host, method, path, headers),) = connection.requests
    assert (host, method, connection.timeout) == ("www.googleapis.com", "GET", 15)
    assert headers["X-Goog-Api-Key"] == KEY
    assert KEY not in path


def test_a_key_that_is_not_ascii_is_not_sent_or_repeated(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    fetch = FakeFetch({})
    key = Secret("made up\nkey")
    scheduled(tmp_path, Clock(), youtube.YouTube(fetch, key)).run()
    assert "printable ASCII" in caplog.text
    assert "made up" not in caplog.text
    assert fetch.asked == []


@pytest.mark.parametrize(
    "body",
    [
        b"<rss><channel>",
        b"<html/>",
        b'<!DOCTYPE rss [<!ENTITY a "aaaa">]><rss><channel>&a;</channel></rss>',
        "<rss><channel/></rss>".encode("utf-16"),
    ],
    ids=["malformed", "not-rss", "doctype", "not-utf-8"],
)
def test_a_bad_feed_saves_nothing(body: bytes, tmp_path: Path) -> None:
    fetch = FakeFetch({google_trends.PATH: body})
    scheduled(tmp_path, Clock(), google_trends.GoogleTrends(fetch)).run()
    assert not (tmp_path / "collected").exists()


@pytest.mark.parametrize("body", [b"{}", b"not JSON"], ids=["shape", "malformed"])
def test_a_bad_list_of_stories_saves_nothing(body: bytes, tmp_path: Path) -> None:
    fetch = FakeFetch({"/v0/topstories.json": body})
    news = hacker_news.HackerNews(fetch, lambda _: None)
    scheduled(tmp_path, Clock(), news).run()
    assert not (tmp_path / "collected").exists()


def test_the_real_sources() -> None:
    assert [(each.name, each.shows_growth) for each in sources()] == [
        ("hacker-news", True),
        ("google-trends", True),
        ("youtube", False),
    ]
    assert sources()[-1].missing_setting() == "YOUTUBE_API_KEY"


def test_where_each_source_stands(tmp_path: Path) -> None:
    clock = Clock()
    news = FakeSource("news", [item("1")])
    video = FakeSource("video", setting="VIDEO_KEY")
    store = DiskCollectionStore(tmp_path)
    collection = scheduled(tmp_path, clock, news, video)

    def status(failures: ScheduledCollection | None = collection) -> SourceStatus:
        found = CollectionStatus([news, video], store, clock, failures)
        return found.of_sources()[0]

    off = CollectionStatus([news, video], store, clock, collection).of_sources()[1]
    assert (off.state, off.missing_setting, off.next_due) == (
        SourceState.OFF,
        "VIDEO_KEY",
        None,
    )
    assert (status().state, status().newest) == (SourceState.NOT_CHECKED, None)

    news.failure = SourceError("made up")
    collection.run()
    failed = status()
    assert (failed.state, failed.failure) == (SourceState.FAILING, "made up")
    assert failed.next_due is not None
    assert failed.next_due - clock.now <= timedelta(hours=1)

    news.failure = None
    clock.advance(hours=1)
    collection.run()
    ok = status()
    assert (ok.state, ok.failure) == (SourceState.OK, None)
    assert ok.newest is not None
    assert ok.next_due == ok.newest + timedelta(hours=24)

    clock.advance(hours=24)
    # A new process knows of no attempt.
    assert status(scheduled(tmp_path, clock, news)).state == SourceState.NOT_CHECKED
    idle = status(None)
    assert (idle.state, idle.newest, idle.next_due) == (
        SourceState.NOT_RUNNING,
        ok.newest,
        None,
    )

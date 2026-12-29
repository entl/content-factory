"""The top stories of Hacker News, as news. https://github.com/HackerNews/API"""

from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from typing import Any

from content_factory.collection.fetch import read_json
from content_factory.collection.items import Item, PreviousCollection
from content_factory.collection.ports import Fetch, SourceError

HOST = "hacker-news.firebaseio.com"
TOP = 100
PAUSE_SECONDS = 0.1  # between two requests


class HackerNews:
    name = "hacker-news"
    attribution = "Hacker News (https://news.ycombinator.com)"
    shows_growth = True

    def __init__(self, fetch: Fetch, pause: Callable[[float], None]) -> None:
        self._fetch = fetch
        self._pause = pause

    def missing_setting(self) -> str | None:
        return None

    def collect(
        self,
        previous: PreviousCollection | None,
        checkpoint: Callable[[], None],
    ) -> Sequence[Item]:
        checkpoint()
        top = self._top_stories()
        items = []
        for story, followed in [
            *((story, False) for story in top),
            *((story, True) for story in _left_the_top(previous, top)),
        ]:
            self._pause(PAUSE_SECONDS)
            checkpoint()
            answer = read_json(self._fetch.get(f"/v0/item/{story}.json"))
            item = _item(story, answer, followed)
            if item is not None:
                items.append(item)
        return items

    def _top_stories(self) -> list[str]:
        answer = read_json(self._fetch.get("/v0/topstories.json"))
        if not isinstance(answer, list):
            raise SourceError("the list of top stories has another shape")
        return [str(each) for each in answer[:TOP] if type(each) is int and each > 0]


def _left_the_top(previous: PreviousCollection | None, top: list[str]) -> list[str]:
    """The stories of the previous top list that are not in this one. One that
    was already followed then is not followed again.
    """
    if previous is None:
        return []
    return [
        item.id
        for item in previous.items
        if not item.followed
        and item.id not in top
        # It becomes part of a path.
        and item.id.isascii()
        and item.id.isdigit()
    ][:TOP]


def _item(story: str, answer: Any, followed: bool) -> Item | None:
    """None for a story that is deleted, dead, missing or unusable."""
    if not isinstance(answer, dict) or answer.get("deleted") or answer.get("dead"):
        return None
    title, link = answer.get("title"), answer.get("url")
    if not isinstance(title, str) or not isinstance(link, str | None):
        return None
    figures = {
        name: answer[key]
        for name, key in (("score", "score"), ("comments", "descendants"))
        if type(answer.get(key)) is int
    }
    item = Item(
        id=story,
        title=title,
        # A story without one is a text on Hacker News itself.
        link=link or f"https://news.ycombinator.com/item?id={story}",
        published_at=_time(answer.get("time")),
        figures=figures,
        followed=followed,
    )
    return item if item.title else None


def _time(seconds: object) -> datetime | None:
    if type(seconds) is not int:
        return None
    try:
        return datetime.fromtimestamp(seconds, UTC)
    except (OverflowError, OSError, ValueError):
        return None

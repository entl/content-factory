"""The most popular videos of YouTube, saved as YouTube gives them."""

import re
from collections.abc import Callable, Sequence
from datetime import datetime
from typing import Any

from content_factory.collection.fetch import read_json
from content_factory.collection.items import Item, PreviousCollection
from content_factory.collection.ports import Fetch, SourceError
from content_factory.settings import YOUTUBE_API_KEY, Secret

HOST = "www.googleapis.com"
PATH = (
    "/youtube/v3/videos?part=snippet,statistics&chart=mostPopular"
    "&regionCode=US&maxResults=50"
)
_VIDEO_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")
_FIGURES = (
    ("views", "viewCount"),
    ("likes", "likeCount"),
    ("comments", "commentCount"),
)


class YouTube:
    name = "youtube"
    attribution = "YouTube (https://www.youtube.com)"
    # YouTube's developer policies (III.E.4) forbid using its data to create new
    # or derived data or metrics without a separate approval, so no growth or
    # other figure is calculated. They also let statistics be stored for at most
    # 30 days; `rules.KEEP_FOR` stays inside that.
    shows_growth = False

    def __init__(self, fetch: Fetch, key: Secret | None) -> None:
        self._fetch = fetch
        self._key = key

    def missing_setting(self) -> str | None:
        return YOUTUBE_API_KEY.name if self._key is None else None

    def collect(
        self,
        previous: PreviousCollection | None,
        checkpoint: Callable[[], None],
    ) -> Sequence[Item]:
        assert self._key is not None, "`missing_setting` said it cannot collect"
        key = self._key.get_secret_value()
        # http.client puts an invalid header value into its error message.
        if not all("!" <= character <= "~" for character in key):
            raise SourceError(
                f"{YOUTUBE_API_KEY.name} must be printable ASCII characters "
                "without spaces"
            )
        checkpoint()
        # In a header: an address can end up in logs.
        answer = read_json(self._fetch.get(PATH, {"X-Goog-Api-Key": key}))
        videos = answer.get("items") if isinstance(answer, dict) else None
        if not isinstance(videos, list):
            raise SourceError("the list of videos has another shape")
        items = (_item(video) for video in videos)
        return [item for item in items if item is not None]


def _item(video: Any) -> Item | None:
    """None for a video that cannot be read."""
    try:
        identifier = video["id"]
        snippet = video["snippet"]
        title = snippet["title"]
        statistics = video.get("statistics", {})
        figures = {
            name: count
            for name, key in _FIGURES
            if (count := _count(statistics.get(key))) is not None
        }
        if not (_VIDEO_ID.fullmatch(identifier) and isinstance(title, str)):
            return None
        published_at = _time(snippet.get("publishedAt"))
    except (KeyError, TypeError, AttributeError):
        return None
    item = Item(
        id=identifier,
        title=title,
        link=f"https://www.youtube.com/watch?v={identifier}",
        published_at=published_at,
        figures=figures,
    )
    return item if item.title else None


def _count(value: object) -> int | None:
    # YouTube writes counts as strings.
    if isinstance(value, str) and value.isascii() and value.isdigit():
        return int(value) if len(value) <= 18 else None
    return None


def _time(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None

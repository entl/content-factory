"""The "Trending now" RSS feed of Google Trends."""

import re
import unicodedata
from collections.abc import Callable, Sequence
from datetime import datetime
from email.utils import parsedate_to_datetime
from xml.etree import ElementTree

from content_factory.collection.items import (
    Headline,
    Item,
    PreviousCollection,
    clean_text,
)
from content_factory.collection.ports import Fetch, SourceError

HOST = "trends.google.com"
PATH = "/trending/rss?geo=US"
HEADLINES = 5
_NAMESPACE = {"ht": "https://trends.google.com/trending/rss"}
# "1000+" or "2,000+": the lower bound of a range.
_TRAFFIC = re.compile(r"([0-9][0-9,]{0,17})\+?")


class GoogleTrends:
    name = "google-trends"
    attribution = "Google Trends (https://trends.google.com)"
    shows_growth = True

    def __init__(self, fetch: Fetch) -> None:
        self._fetch = fetch

    def missing_setting(self) -> str | None:
        return None

    def collect(
        self,
        previous: PreviousCollection | None,
        checkpoint: Callable[[], None],
    ) -> Sequence[Item]:
        checkpoint()
        feed = _parse(self._fetch.get(PATH))
        items = (_item(element) for element in feed.findall("item"))
        return [item for item in items if item is not None]


def _parse(body: bytes) -> ElementTree.Element:
    """The feed's channel."""
    try:
        text = body.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise SourceError("the feed is not UTF-8") from None
    # Refused before parsing: declared entities can grow without bound.
    if "<!DOCTYPE" in text or "<!ENTITY" in text:
        raise SourceError("the feed declares a document type")
    try:
        root = ElementTree.fromstring(text)
    except ElementTree.ParseError:
        raise SourceError("the feed is not XML") from None
    channel = root.find("channel")
    if channel is None:
        raise SourceError("the answer is not an RSS feed")
    return channel


def _item(element: ElementTree.Element) -> Item | None:
    title = clean_text(element.findtext("title", ""))
    if not title:
        return None
    traffic = _TRAFFIC.fullmatch(
        element.findtext("ht:approx_traffic", "", _NAMESPACE).strip()
    )
    figures = (
        {"traffic_lower_bound": int(traffic[1].replace(",", ""))} if traffic else {}
    )
    return Item(
        id=" ".join(unicodedata.normalize("NFKC", title).casefold().split()),
        title=title,
        link=element.findtext("link"),
        published_at=_time(element.findtext("pubDate")),
        figures=figures,
        headlines=_headlines(element),
    )


def _headlines(element: ElementTree.Element) -> tuple[Headline, ...]:
    found = (
        Headline(
            title=news.findtext("ht:news_item_title", "", _NAMESPACE),
            source=news.findtext("ht:news_item_source", "", _NAMESPACE),
            link=news.findtext("ht:news_item_url", None, _NAMESPACE),
        )
        for news in element.findall("ht:news_item", _NAMESPACE)
    )
    return tuple(headline for headline in found if headline.title)[:HEADLINES]


def _time(text: str | None) -> datetime | None:
    if text is None:
        return None
    try:
        time = parsedate_to_datetime(text)
    except (TypeError, ValueError, OverflowError):
        return None
    return time if time.tzinfo else None

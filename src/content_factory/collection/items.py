"""What a source returns and what is saved of it.

All of its text was written by strangers. It is cleaned here, where the values
are made, so that no source can forget to.
"""

import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from urllib.parse import urlsplit

TITLE_LIMIT = 500  # characters
LINK_LIMIT = 2_000  # characters


def clean_text(text: str) -> str:
    """Without control characters and lone surrogates, which UTF-8 cannot hold,
    and no longer than a title may be.
    """
    kept = "".join(c for c in text if unicodedata.category(c) not in ("Cc", "Cs"))
    return kept.strip()[:TITLE_LIMIT]


def clean_link(link: str | None) -> str | None:
    """The link, or None when it is not a web address that may be kept."""
    if link is None or len(link) > LINK_LIMIT:
        return None
    if any(unicodedata.category(c) in ("Cc", "Cs") for c in link):
        return None
    try:
        parts = urlsplit(link)
    except ValueError:
        return None
    return link if parts.scheme in ("http", "https") and parts.netloc else None


@dataclass(frozen=True)
class Headline:
    title: str
    source: str
    link: str | None

    def __post_init__(self) -> None:
        object.__setattr__(self, "title", clean_text(self.title))
        object.__setattr__(self, "source", clean_text(self.source))
        object.__setattr__(self, "link", clean_link(self.link))


@dataclass(frozen=True)
class Item:
    id: str  # stable from one collection to the next
    title: str
    link: str | None
    published_at: datetime | None
    figures: Mapping[str, int]
    headlines: tuple[Headline, ...] = ()
    # Read again after it left the source's top list, so that its growth is known.
    followed: bool = False

    def __post_init__(self) -> None:
        object.__setattr__(self, "title", clean_text(self.title))
        object.__setattr__(self, "link", clean_link(self.link))


@dataclass(frozen=True)
class PreviousItem:
    id: str
    figures: Mapping[str, int]
    followed: bool


@dataclass(frozen=True)
class PreviousCollection:
    collected_at: datetime
    items: tuple[PreviousItem, ...]


@dataclass(frozen=True)
class Growth:
    previous: int
    since: datetime  # when the previous value was collected
    change: int


@dataclass(frozen=True)
class Entry:
    item: Item
    growth: Mapping[str, Growth] = field(default_factory=dict)


@dataclass(frozen=True)
class Collection:
    source: str
    collected_at: datetime
    attribution: str
    entries: tuple[Entry, ...]

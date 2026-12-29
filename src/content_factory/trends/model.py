"""A trend. Its values are cleaned and checked when it is made."""

import re
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from enum import StrEnum
from types import MappingProxyType

from content_factory.trends.errors import InvalidTrend
from content_factory.trends.identity import file_name, identity

_NAME_LENGTH = 100
_TEXT_LENGTH = 500
_ADDRESS_LENGTH = 2000
_ADDRESS = re.compile(r"https?://\S+")


class Stage(StrEnum):
    RISING = "rising"
    PEAK = "peak"
    FADING = "fading"


class Detail(StrEnum):
    """What is known about a trend, in the order of the file's headings."""

    TOPICS = "Topics"
    VISUALS = "Visuals"
    STORIES = "Stories"
    HOOKS = "Hooks"
    SOUNDS = "Sounds"
    FORMATS_AND_LENGTHS = "Formats and lengths"
    CAPTION_STYLES = "Caption styles"
    COMMENT_SENTIMENT = "Comment sentiment"
    POSTING_TIMES = "Posting times"
    CROWDING = "Crowding"


@dataclass(frozen=True)
class Evidence:
    """Where and when the trend was seen, and what was seen there."""

    seen: date
    address: str
    text: str

    def __post_init__(self) -> None:
        _check_date(self.seen, "an evidence date")
        _check_characters(self.address, "an address", _ADDRESS_LENGTH)
        if not _ADDRESS.fullmatch(self.address):
            raise InvalidTrend("an address is not http or https without spaces")
        text = _one_line(self.text, "an evidence text", _TEXT_LENGTH)
        object.__setattr__(self, "text", text)


@dataclass(frozen=True)
class Trend:
    """`details` holds only the sections that something is known about."""

    name: str
    stage: Stage
    last_seen: date
    evidence: Sequence[Evidence]
    details: Mapping[Detail, Sequence[str]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        name = trend_name(self.name)
        _check_date(self.last_seen, "the last-seen date")
        if not self.evidence:
            raise InvalidTrend("there is no evidence")
        details = {
            detail: tuple(
                _one_line(text, "a detail", _TEXT_LENGTH)
                for text in self.details[detail]
            )
            for detail in Detail
            if self.details.get(detail)
        }
        object.__setattr__(self, "name", name)
        object.__setattr__(self, "evidence", tuple(self.evidence))
        object.__setattr__(self, "details", MappingProxyType(details))

    @property
    def identity(self) -> str:
        return identity(self.name)

    @property
    def file_name(self) -> str:
        return file_name(self.name)


@dataclass(frozen=True)
class SkippedTrend:
    name: str
    archived: bool
    reason: str  # never any of the file's content


@dataclass(frozen=True)
class TrendListing:
    active: tuple[Trend, ...]
    archived: tuple[Trend, ...]
    skipped: tuple[SkippedTrend, ...]


def trend_name(value: str) -> str:
    """`value` as a trend's name. Raises `InvalidTrend` when it can be none."""
    name = _one_line(value, "the name", _NAME_LENGTH)
    identity(name)  # refuses a name that no trend can be found by
    return name


def _one_line(value: str, what: str, limit: int) -> str:
    """`value` with every run of whitespace, line breaks included, as one space."""
    line = " ".join(value.split())
    _check_characters(line, what, limit)
    return line


def _check_characters(value: str, what: str, limit: int) -> None:
    if not value:
        raise InvalidTrend(f"{what} is blank")
    if len(value) > limit:
        raise InvalidTrend(f"{what} is longer than {limit} characters")
    # Cs is half of a surrogate pair, which UTF-8 cannot hold.
    if any(unicodedata.category(c) in ("Cc", "Cs") for c in value):
        raise InvalidTrend(f"{what} holds a character that is not text")


def _check_date(value: date, what: str) -> None:
    # A datetime is a date too, but would be written with its time.
    if isinstance(value, datetime):
        raise InvalidTrend(f"{what} is not a plain date")

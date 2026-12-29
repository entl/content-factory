"""When a source is due, how long collections are kept and how growth is found."""

import re
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta

from content_factory.collection.items import (
    Entry,
    Growth,
    Item,
    PreviousCollection,
    PreviousItem,
)

DUE_AFTER = timedelta(hours=24)
RETRY_AFTER = timedelta(hours=1)
# Inside the 30 days for which YouTube lets its data be stored, with a margin.
KEEP_FOR = timedelta(days=28)

_STAMP = "%Y%m%dT%H%M%S%fZ"
_NAME = re.compile(r"(\d{8}T\d{12}Z)\.json")


def collection_name(collected_at: datetime) -> str:
    return f"{collected_at.astimezone(UTC):{_STAMP}}.json"


def collected_at(name: str) -> datetime | None:
    """When the collection of this file name was made; None for another name."""
    match = _NAME.fullmatch(name)
    if match is None:
        return None
    try:
        return datetime.strptime(match[1], _STAMP).replace(tzinfo=UTC)
    except ValueError:
        return None


def is_due(now: datetime, newest: datetime | None, failed_at: datetime | None) -> bool:
    """`newest` must not be later than `now`."""
    if failed_at is not None and now - failed_at < RETRY_AFTER:
        return False
    return newest is None or now - newest >= DUE_AFTER


def is_expired(now: datetime, made_at: datetime) -> bool:
    return now - made_at > KEEP_FOR


def with_growth(
    items: Sequence[Item], previous: PreviousCollection | None
) -> tuple[Entry, ...]:
    """Each figure found for the same ID before gets its growth since then."""
    if previous is None:
        return tuple(Entry(item) for item in items)
    before = {item.id: item for item in previous.items}
    return tuple(
        Entry(item, _growth(item, before.get(item.id), previous.collected_at))
        for item in items
    )


def _growth(
    item: Item, before: PreviousItem | None, since: datetime
) -> dict[str, Growth]:
    if before is None:
        return {}
    return {
        name: Growth(before.figures[name], since, value - before.figures[name])
        for name, value in item.figures.items()
        if name in before.figures
    }

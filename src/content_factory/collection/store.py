"""Collections as JSON files, `DATA_DIR/collected/<source>/<UTC time>.json`."""

import json
import stat
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from content_factory.collection import rules
from content_factory.collection.items import (
    Collection,
    Entry,
    PreviousCollection,
    PreviousItem,
)
from content_factory.collection.ports import UnusableCollection
from content_factory.files import (
    UnusableText,
    check_destination,
    is_link,
    is_temporary,
    read_text,
    write_atomically,
)

FOLDER = "collected"
FORMAT_VERSION = 1


@dataclass(frozen=True)
class CollectionFile:
    source: str
    made_at: datetime
    path: Path


class DiskCollectionStore:
    def __init__(self, data_dir: Path) -> None:
        self._data_dir = data_dir
        self._root = data_dir / FOLDER

    def files_after(
        self, after: Mapping[str, datetime], not_after: datetime
    ) -> list[CollectionFile]:
        """Each source's collections newer than its time in `after`, newest first.

        All of a source's collections when it has no time there. No link is
        followed.
        """
        found = [
            CollectionFile(folder.name, made_at, path)
            for folder in self._source_folders()
            for path in _regular_files(folder)
            if (made_at := rules.collected_at(path.name))
            and made_at <= not_after
            and (folder.name not in after or made_at > after[folder.name])
        ]
        return sorted(found, key=lambda file: (file.made_at, file.source), reverse=True)

    def newest_time(self, source: str, not_after: datetime) -> datetime | None:
        newest = self._newest_file(source, not_after)
        return None if newest is None else newest[0]

    def newest(self, source: str, not_after: datetime) -> PreviousCollection | None:
        newest = self._newest_file(source, not_after)
        if newest is None:
            return None
        made_at, path = newest
        try:
            saved = json.loads(read_text(path))
            if saved["version"] != FORMAT_VERSION:
                raise ValueError("another format")
            items = tuple(_previous_item(item) for item in saved["items"])
        except (
            UnusableText,
            ValueError,
            TypeError,
            KeyError,
            AttributeError,
            RecursionError,
        ):
            raise UnusableCollection(f"{source}/{path.name}") from None
        return PreviousCollection(made_at, items)

    def save(self, collection: Collection) -> None:
        path = (
            self._root
            / collection.source
            / rules.collection_name(collection.collected_at)
        )
        check_destination(self._data_dir, path)
        content = {
            "version": FORMAT_VERSION,
            "source": collection.source,
            "collected_at": collection.collected_at.isoformat(),
            "attribution": collection.attribution,
            "items": [_saved_item(entry) for entry in collection.entries],
        }
        write_atomically(path, json.dumps(content, ensure_ascii=False).encode())

    def delete_expired(self, now: datetime) -> Sequence[str]:
        """Also what an interrupted write left. No link is followed."""
        failed = []
        for folder in self._source_folders():
            try:
                files = list(_regular_files(folder))
            except OSError as error:
                failed.append(f"{folder.name}: {type(error).__name__}")
                continue
            for path in files:
                made_at = rules.collected_at(path.name)
                expired = made_at is not None and rules.is_expired(now, made_at)
                if not (expired or is_temporary(path)):
                    continue
                try:
                    path.unlink(missing_ok=True)
                except OSError as error:
                    failed.append(f"{folder.name}/{path.name}: {type(error).__name__}")
        return failed

    def _source_folders(self) -> list[Path]:
        if is_link(self._root) or not self._root.is_dir():
            return []
        return [
            path for path in self._root.iterdir() if path.is_dir() and not is_link(path)
        ]

    def _newest_file(
        self, source: str, not_after: datetime
    ) -> tuple[datetime, Path] | None:
        folder = self._root / source
        if not folder.is_dir():
            return None
        made = [
            (made_at, path)
            for path in _regular_files(folder)
            if (made_at := rules.collected_at(path.name)) and made_at <= not_after
        ]
        return max(made, default=None)


def _regular_files(folder: Path) -> Iterator[Path]:
    for path in folder.iterdir():
        # lstat: a link is not a regular file, whatever it leads to.
        try:
            mode = path.lstat().st_mode
        except FileNotFoundError:  # deleted since the folder was listed
            continue
        if stat.S_ISREG(mode):
            yield path


def _previous_item(saved: dict[str, Any]) -> PreviousItem:
    identifier, figures = saved["id"], saved["figures"]
    followed = saved.get("followed", False)
    if not (
        isinstance(identifier, str)
        and all(type(value) is int for value in figures.values())
        and isinstance(followed, bool)
    ):
        raise ValueError("not an item")
    return PreviousItem(identifier, dict(figures), followed)


def _saved_item(entry: Entry) -> dict[str, Any]:
    item = entry.item
    saved: dict[str, Any] = {
        "id": item.id,
        "title": item.title,
        "link": item.link,
        "published_at": item.published_at and item.published_at.isoformat(),
        "figures": dict(item.figures),
    }
    if entry.growth:
        saved["growth"] = {
            name: {
                "previous": growth.previous,
                "since": growth.since.isoformat(),
                "change": growth.change,
            }
            for name, growth in entry.growth.items()
        }
    if item.headlines:
        saved["headlines"] = [
            {"title": each.title, "source": each.source, "link": each.link}
            for each in item.headlines
        ]
    if item.followed:
        saved["followed"] = True
    return saved

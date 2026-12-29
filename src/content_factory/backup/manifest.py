"""The list of what a backup holds, as it is written into the backup."""

import json
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Any

from content_factory.backup.database import DatabaseState, SequencePosition, Table

ENTRY = "manifest.json"
_FORMAT = "content-factory-backup"
_VERSION = 1


@dataclass(frozen=True)
class Digest:
    size: int
    sha256: str


@dataclass(frozen=True)
class Manifest:
    created_at: datetime
    entries: Mapping[str, Digest]
    database: DatabaseState

    def to_json(self) -> bytes:
        document = {
            "format": _FORMAT,
            "version": _VERSION,
            "created_at": self.created_at.isoformat(),
            "entries": {name: asdict(each) for name, each in self.entries.items()},
            "tables": {
                table.name: {"columns": table.columns, "rows": table.rows}
                for table in self.database.tables
            },
            "sequences": [asdict(each) for each in self.database.sequences],
            "migrations": self.database.migrations,
            "saver_version": self.database.saver_version,
        }
        return json.dumps(document, indent=2).encode()

    @classmethod
    def from_json(cls, content: bytes) -> "Manifest":
        """Raises ValueError when it is not the manifest of a backup."""
        try:
            return cls._parse(json.loads(content))
        except (KeyError, TypeError, AttributeError, RecursionError):
            raise ValueError("not a backup manifest") from None

    @classmethod
    def _parse(cls, document: Any) -> "Manifest":
        if document["format"] != _FORMAT or document["version"] != _VERSION:
            raise ValueError("not a backup manifest of a known version")
        created_at = datetime.fromisoformat(document["created_at"])
        if created_at.tzinfo is None:
            raise ValueError("a time without a zone")
        database = DatabaseState(
            tables=tuple(
                Table(name, tuple(each["columns"]), int(each["rows"]))
                for name, each in document["tables"].items()
            ),
            sequences=tuple(SequencePosition(**each) for each in document["sequences"]),
            migrations=tuple(int(each) for each in document["migrations"]),
            saver_version=int(document["saver_version"]),
        )
        entries = {name: Digest(**each) for name, each in document["entries"].items()}
        return cls(created_at, entries, database)

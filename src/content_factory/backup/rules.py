"""What a backup holds and is called, when one is due and which ones are removed."""

import re
from collections.abc import Iterable, Sequence
from datetime import UTC, datetime, timedelta
from pathlib import PurePath

from content_factory.files import SKIPPED_FOLDERS, is_temporary

TOP_FOLDERS = (
    "memory",
    "designs",
    "design-jobs",
    "design-pictures",
    "serials",
    "policy",
)
TOP_FILES = (("voices.json",), ("voice", "usage.jsonl"))
# The parts of DATA_DIR in which installed or generated folders are left out.
_PRODUCING = ("designs", "design-jobs", "serials")
_VIDEO = (".mp4", ".m4v", ".mov", ".webm", ".mkv", ".avi", ".mpg", ".mpeg", ".wmv")
_AUDIO = (".mp3", ".wav", ".m4a", ".aac", ".ogg", ".oga", ".opus", ".flac", ".aif")
_MEDIA = (*_VIDEO, *_AUDIO, ".aiff", ".wma")
_SECRET_NAMES = frozenset({".env", ".npmrc", ".netrc"})
_SECRET_ENDINGS = (".pem", ".key")
_LEDGER = ("voice", "usage.jsonl")

KEPT = 14
DUE_AFTER = timedelta(hours=24)
RETRY_AFTER = timedelta(hours=1)

_STAMP = "%Y%m%dT%H%M%S%fZ"
_FINAL_NAME = re.compile(r"content-factory-backup-(\d{8}T\d{12}Z)\.zip")
_PARTIAL_NAME = re.compile(r"\.content-factory-backup-\d{8}T\d{12}Z\.zip\.partial")


def archive_name(created_at: datetime) -> str:
    return f"content-factory-backup-{created_at.astimezone(UTC):{_STAMP}}.zip"


def partial_name(final_name: str) -> str:
    return f".{final_name}.partial"


def is_archive_name(name: str) -> bool:
    return _FINAL_NAME.fullmatch(name) is not None


def is_partial_name(name: str) -> bool:
    return _PARTIAL_NAME.fullmatch(name) is not None


def is_skipped_folder(parts: Sequence[str]) -> bool:
    """Whether the folder at `parts` in DATA_DIR is left out with all it holds.

    A design or serial that itself has such a name is kept.
    """
    return len(parts) >= 3 and parts[0] in _PRODUCING and parts[-1] in SKIPPED_FOLDERS


def _is_secret(name: str) -> bool:
    name = name.lower()
    if name.startswith(".env.") and name != ".env.example":
        return True
    return name in _SECRET_NAMES or name.endswith(_SECRET_ENDINGS)


def reason_to_leave_out(parts: Sequence[str]) -> str | None:
    """Why the file at `parts`, in a backed up folder, is not backed up."""
    name = parts[-1]
    if _is_secret(name):
        return "secret files"
    if parts[0] == "serials":
        if len(parts) == 2 and name.startswith(".") and name.endswith(".lock"):
            return "lock files"
        if name.lower().endswith(_MEDIA):
            return "video and audio files"
    if is_temporary(PurePath(name)):
        return "temporary files"
    return None


def is_covered(parts: Sequence[str]) -> bool:
    """Whether a backup holds the file at `parts` in DATA_DIR, if it is there."""
    if tuple(parts) in TOP_FILES:
        return True
    return (
        len(parts) >= 2
        and parts[0] in TOP_FOLDERS
        and not any(is_skipped_folder(parts[:end]) for end in range(1, len(parts)))
        and reason_to_leave_out(parts) is None
    )


def is_safe_name(name: str) -> bool:
    """Whether a relative `/` path stays where it is put, also on Windows."""
    return (
        "\\" not in name
        and ":" not in name
        and "\0" not in name
        # An empty part is an absolute path or a doubled slash; Windows drops
        # trailing dots and spaces, so `.. ` would climb like `..`.
        and all(part and not part.endswith((".", " ")) for part in name.split("/"))
    )


def held_content(parts: Sequence[str], content: bytes) -> bytes:
    """What of a file's content goes into a backup."""
    if tuple(parts) == _LEDGER:
        # A line still being written would make the restored ledger unreadable.
        return content[: content.rfind(b"\n") + 1]
    return content


def is_due(
    now: datetime, newest_good: datetime | None, failed_at: datetime | None
) -> bool:
    """`newest_good` must not be later than `now`."""
    if failed_at is not None and now - failed_at < RETRY_AFTER:
        return False
    return newest_good is None or now - newest_good > DUE_AFTER


def removable(newest_first: Iterable[str], just_made: str) -> list[str]:
    """The good backups to delete; `just_made` is among those that are kept."""
    others = [name for name in newest_first if name != just_made]
    return others[KEPT - 1 :]

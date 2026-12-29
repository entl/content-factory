"""Where notices go, and the file that remembers the last one."""

import json
import logging
from datetime import datetime
from pathlib import Path

from content_factory.backup.notices import NotSent
from content_factory.files import write_atomically
from content_factory.telegram.client import TelegramClient, TelegramError

NOTICE_FILE = "backup-notice.json"
_log = logging.getLogger(__name__)


class TelegramNotices:
    def __init__(self, client: TelegramClient, owner_id: int) -> None:
        self._client = client
        self._owner_id = owner_id

    def send(self, text: str) -> None:
        try:
            self._client.send_message(self._owner_id, text)
        except TelegramError as error:  # its message holds no token or address
            _log.warning("the backup notice could not be sent: %s", error)
            raise NotSent from None


class LoggedNotices:
    def send(self, text: str) -> None:
        _log.warning("%s", text)


class NoNotices:
    """A command without Telegram: `serve` is left to report it."""

    def send(self, text: str) -> None:
        raise NotSent


class NoticeFile:
    def __init__(self, data_dir: Path) -> None:
        self._path = data_dir / NOTICE_FILE

    def sent_at(self) -> datetime | None:
        """None also when the file cannot be read."""
        try:
            sent_at = datetime.fromisoformat(
                json.loads(self._path.read_bytes())["sent_at"]
            )
        except (OSError, ValueError, KeyError, TypeError, RecursionError):
            return None
        return sent_at if sent_at.tzinfo else None

    def record(self, sent_at: datetime) -> None:
        # A missing DATA_DIR is not created: the next backup would find it empty.
        if not self._path.parent.is_dir():
            raise FileNotFoundError(2, "DATA_DIR does not exist")
        write_atomically(
            self._path, json.dumps({"sent_at": sent_at.isoformat()}).encode()
        )

    def clear(self) -> None:
        self._path.unlink(missing_ok=True)

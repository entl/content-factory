"""DATA_DIR/voice/usage.jsonl: every request, written before it is sent.

The file is only appended to. Use it only while holding `lock`.
"""

import json
import os
import uuid
from collections.abc import Iterable, Iterator
from collections.abc import Set as AbstractSet
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path

from content_factory.elevenlabs import BOUGHT, NOT_SENT, REJECTED, UNKNOWN
from content_factory.errors import VoiceError
from content_factory.locking import Locked, file_lock

# Where the ledger is in DATA_DIR.
LEDGER_FOLDER = "voice"
LEDGER_FILE = "usage.jsonl"


@contextmanager
def lock(folder: Path) -> Iterator[None]:
    """Hold the only `voice` run of this folder."""
    try:
        with file_lock(folder / "lock"):
            yield
    except Locked:
        raise VoiceError(
            "another voice run is using this data folder; try again when it ends"
        ) from None


class Unresolved(VoiceError):
    """Requests that may have been paid for and have no usable saved response."""

    def __init__(self, requests: tuple[str, ...]) -> None:
        super().__init__(f"requests with an unknown outcome: {', '.join(requests)}")
        self.requests = requests


@dataclass
class Request:
    key: str
    time: datetime
    estimate: int
    episode: str | None = None  # `<slug>/ep-NN`; sound requests only
    outcome: str = UNKNOWN  # until an outcome is recorded
    credits: int | None = None
    estimated: bool = True  # until a reported cost is recorded

    @property
    def counted(self) -> int:
        return self.estimate if self.credits is None else self.credits


def _count(value: object) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise ValueError("not a count")
    return value


class Ledger:
    def __init__(self, path: Path) -> None:
        """Read the whole file. A line that cannot be read stops everything."""
        self.path = path
        self._requests: dict[str, Request] = {}
        try:
            data = path.read_bytes()
        except FileNotFoundError:
            return
        for number, line in enumerate(data.splitlines(keepends=True), start=1):
            try:
                self._read(line)
            except (ValueError, TypeError, KeyError, RecursionError):
                raise VoiceError(
                    f"{path}: line {number} cannot be read, so nothing will be spent"
                ) from None

    def _read(self, line: bytes) -> None:
        # Without its newline, the next entry would be appended to this line.
        if not line.endswith(b"\n"):
            raise ValueError("a cut-off line")
        entry = json.loads(line.decode())
        number = entry["id"]
        if not isinstance(number, str):
            raise TypeError("an id that is not a string")
        if "outcome" in entry:
            request = self._requests[number]
            if request.credits is not None:
                raise ValueError("a second outcome")
            if entry["outcome"] not in (BOUGHT, NOT_SENT, REJECTED, UNKNOWN):
                raise ValueError("an unknown outcome")
            request.outcome = entry["outcome"]
            request.credits = _count(entry["credits"])
            request.estimated = entry.get("estimated") is True
            return
        time = datetime.fromisoformat(entry["time"])
        key = entry["key"]
        if number in self._requests or time.tzinfo is None or not isinstance(key, str):
            raise ValueError("not a request")
        episode = entry.get("episode")
        if episode is not None and not isinstance(episode, str):
            raise TypeError("an episode that is not a string")
        self._requests[number] = Request(key, time, _count(entry["estimate"]), episode)

    def _append(self, entry: dict[str, object]) -> None:
        with open(self.path, "ab") as file:
            file.write(json.dumps(entry).encode() + b"\n")
            file.flush()
            os.fsync(file.fileno())

    def start(self, key: str, estimate: int, episode: str | None = None) -> str:
        """Record a request that is about to be sent, and return its ID."""
        number = uuid.uuid4().hex
        time = datetime.now(UTC)
        entry: dict[str, object] = {
            "id": number,
            "time": time.isoformat(),
            "key": key,
            "estimate": estimate,
        }
        if episode is not None:
            entry["episode"] = episode
        self._append(entry)
        self._requests[number] = Request(key, time, estimate, episode)
        return number

    def finish(self, number: str, outcome: str, credits: int, estimated: bool) -> None:
        """Record what became of a request. `estimated`: no cost was reported."""
        entry: dict[str, object] = {
            "id": number,
            "outcome": outcome,
            "credits": credits,
        }
        if estimated:
            entry["estimated"] = True
        self._append(entry)
        self._requests[number].outcome = outcome
        self._requests[number].credits = credits
        self._requests[number].estimated = estimated

    def requests(self) -> dict[str, Request]:
        """Copies of all requests, by ID."""
        return {number: replace(request) for number, request in self._requests.items()}

    def month_credits(self, now: datetime | None = None) -> int:
        """Credits of the requests sent in the calendar month, UTC, of `now`, which
        is the present when not given.
        """
        now = (now or datetime.now(UTC)).astimezone(UTC)
        month = (now.year, now.month)
        total = 0
        for request in self._requests.values():
            time = request.time.astimezone(UTC)
            if (time.year, time.month) == month:
                total += request.counted
        return total

    def episode_credits(self, episode: str) -> int:
        """Credits of all requests recorded for this episode, whenever sent."""
        return sum(
            request.counted
            for request in self._requests.values()
            if request.episode == episode
        )

    def requests_since(self, keys: AbstractSet[str], since: datetime) -> list[Request]:
        """The requests for these keys that were sent at or after `since`."""
        return [
            request
            for request in self._requests.values()
            if request.key in keys and request.time >= since
        ]

    def bought_credits(self, key: str) -> int | None:
        """What the latest request that bought this key cost."""
        for request in reversed(self._requests.values()):
            if request.key == key and request.outcome == BOUGHT:
                return request.credits
        return None

    def paid_requests(self, key: str) -> tuple[str, ...]:
        """The requests for this key that were bought or have an unknown outcome."""
        return tuple(
            number
            for number, request in self._requests.items()
            if request.key == key and request.outcome in (BOUGHT, UNKNOWN)
        )

    def may_be_paid(self, key: str) -> bool:
        return bool(self.paid_requests(key))

    def require_approval(self, keys: Iterable[str], approved: AbstractSet[str]) -> None:
        """For keys with no usable saved response: raises `Unresolved` unless every
        request that may have been paid for them is approved to be sent again.
        """
        paid = tuple(number for key in keys for number in self.paid_requests(key))
        if not set(paid) <= approved:
            raise Unresolved(paid)

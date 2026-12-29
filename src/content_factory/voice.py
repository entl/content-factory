"""`content-factory voice`: an episode's voice track and word timings."""

import hashlib
import json
import re
from collections.abc import Iterator
from collections.abc import Set as AbstractSet
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from content_factory import elevenlabs
from content_factory.errors import VoiceError
from content_factory.files import replace_file, write_atomically, write_temporary
from content_factory.ledger import LEDGER_FILE, LEDGER_FOLDER, Ledger, lock
from content_factory.lines import Row, read_lines
from content_factory.settings import (
    DATA_DIR,
    ELEVENLABS_API_KEY,
    ELEVENLABS_MONTHLY_CREDITS,
    VOICE_MAX_CREDITS_PER_TAKE,
    load_settings,
)


@dataclass(frozen=True)
class Result:
    folder: Path
    credits: int  # used by this run
    reused: int  # spoken rows this run did not buy


def _key(row: Row) -> str:
    # A JSON list keeps the three values apart whatever they hold.
    identity = json.dumps([row.text, row.voice_id, elevenlabs.MODEL])
    return hashlib.sha256(identity.encode()).hexdigest()


class _Take:
    """One run over the spoken rows of an episode, under the lock."""

    def __init__(
        self, folder: Path, rows: list[Row], max_credits: int, monthly: int
    ) -> None:
        self.folder = folder
        self.max_credits = max_credits
        self.monthly = monthly
        self.ledger = Ledger(folder / LEDGER_FILE)
        # Each distinct spoken row, in order of first use.
        self.rows: dict[str, Row] = {}
        for row in rows:
            if row.spoken:
                self.rows.setdefault(_key(row), row)
        self.speech: dict[str, elevenlabs.Speech] = {}
        for key in self.rows:
            try:
                body = self._saved(key).read_bytes()
            except FileNotFoundError:
                continue
            if speech := elevenlabs.read_speech(body):
                self.speech[key] = speech
        self.credits = 0  # recorded by this run
        self.in_flight = 0  # the estimate of a request with no recorded outcome
        self.requests = 0

    def _saved(self, key: str) -> Path:
        return self.folder / f"{key}.json"

    def missing(self) -> list[str]:
        """The keys of the rows with no usable saved response."""
        return [key for key in self.rows if key not in self.speech]

    def unresolved(self) -> list[str]:
        """The missing rows that may already have been paid for."""
        return [key for key in self.missing() if self.ledger.may_be_paid(key)]

    def credits_to_buy(self) -> int:
        return sum(len(self.rows[key].text) for key in self.missing())

    def total_credits(self) -> int:
        """The whole take: recorded costs of saved rows, estimates for the rest."""
        total = self.credits_to_buy()
        for key in self.speech:
            recorded = self.ledger.bought_credits(key)
            total += len(self.rows[key].text) if recorded is None else recorded
        return total

    def _check_credits(self) -> None:
        total, to_buy = self.total_credits(), self.credits_to_buy()
        if total > self.max_credits:
            raise VoiceError(
                f"the take needs {total} credits, more than "
                f"VOICE_MAX_CREDITS_PER_TAKE ({self.max_credits})"
            )
        used = self.ledger.month_credits()
        if to_buy > self.monthly - used:
            raise VoiceError(
                f"the rows still to buy need {to_buy} credits, but only "
                f"{max(self.monthly - used, 0)} are left this month "
                f"({used} used, ELEVENLABS_MONTHLY_CREDITS is {self.monthly})"
            )

    def buy(self, api_key: str, resend: bool) -> None:
        """Request every row that has no usable saved response."""
        unresolved = self.unresolved()
        if unresolved and not resend:
            names = ", ".join(f"rows[{self.rows[key].line}]" for key in unresolved)
            raise VoiceError(
                f"unresolved: {names} may already have been paid for, but no usable "
                "response is saved. Run again with --resend to send again"
            )
        for key in self.missing():
            self._check_credits()
            self._buy_row(api_key, key, self.rows[key])

    def _buy_row(self, api_key: str, key: str, row: Row) -> None:
        estimate = len(row.text)
        number = self.ledger.start(key, estimate)
        self.in_flight = estimate
        self.requests += 1
        reply = elevenlabs.request_speech(api_key, row.voice_id, row.text)

        credits, estimated = reply.cost, False
        free_without_cost = credits is None and reply.outcome == elevenlabs.REJECTED
        if reply.outcome == elevenlabs.NOT_SENT or free_without_cost:
            credits = 0
        elif credits is None:
            credits, estimated = estimate, True
        self.ledger.finish(number, reply.outcome, credits, estimated)
        self.credits += credits
        self.in_flight = 0

        where = f"rows[{row.line}]"
        if reply.outcome == elevenlabs.NOT_SENT:
            raise VoiceError(
                f"{where}: could not connect to ElevenLabs ({reply.problem}); "
                "nothing was sent for this row"
            )
        if reply.outcome == elevenlabs.REJECTED:
            raise VoiceError(
                f"{where}: ElevenLabs rejected the request ({reply.problem})"
            )
        if reply.outcome == elevenlabs.UNKNOWN:
            raise VoiceError(
                f"{where}: the request failed after connecting ({reply.problem}); "
                "credits may have been spent. It is sent again only with --resend"
            )

        write_atomically(self._saved(key), reply.body)
        speech = elevenlabs.read_speech(reply.body)
        if speech is None:
            raise VoiceError(
                f"{where}: the response has no usable audio or alignment; it is "
                "saved and its credits were spent. The row is sent again only with "
                "--resend"
            )
        self.speech[key] = speech


def _outputs(rows: list[Row], speech: dict[str, elevenlabs.Speech]) -> dict[str, bytes]:
    """The three output files, by name."""
    audio = bytearray()
    words: list[dict[str, object]] = []
    timed: list[dict[str, object]] = []
    samples = 0
    cue = 0.0
    formats: dict[tuple[int, int], int] = {}  # format to the first row that has it
    for row in rows:
        if not row.spoken:
            timed.append(
                {"line": row.line, "type": row.type, "text": row.text, "cue": cue}
            )
            continue
        part = speech[_key(row)]
        part_format = (part.audio.sample_rate, part.audio.channel_mode)
        formats.setdefault(part_format, row.line)
        if len(formats) > 1:
            raise VoiceError(
                f"rows[{next(iter(formats.values()))}] and rows[{row.line}] have "
                "audio with different sample rates or channel modes"
            )
        offset = samples / part.audio.sample_rate
        spoken = [
            {
                "word": word.text,
                "start": round(offset + word.start, 3),
                "end": round(offset + word.end, 3),
                "line": row.line,
                "speaker": row.speaker,
            }
            for word in part.words
        ]
        words += spoken
        cue = round(offset + part.words[-1].end, 3)
        timed.append(
            {
                "line": row.line,
                "type": row.type,
                "speaker": row.speaker,
                "text": row.text,
                "start": spoken[0]["start"],
                "end": cue,
            }
        )
        audio += part.audio.frames
        samples += part.audio.samples

    def encode(value: object) -> bytes:
        return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode()

    return {
        "voice.mp3": bytes(audio),
        "words.json": encode(words),
        "lines_timed.json": encode(timed),
    }


def _write(folder: Path, files: dict[str, bytes]) -> None:
    folder.mkdir(exist_ok=True)
    # All written before any is replaced, so a full disk changes nothing.
    written: list[tuple[Path, Path]] = []
    try:
        for name, data in files.items():
            written.append((write_temporary(folder / name, data), folder / name))
        for temporary, path in written:
            replace_file(temporary, path)
    finally:
        for temporary, _ in written:
            temporary.unlink(missing_ok=True)


@dataclass(frozen=True)
class VoiceSettings:
    data_dir: Path
    api_key: str
    monthly_credits: int
    max_credits_per_take: int


def load_voice_settings() -> VoiceSettings:
    """The settings a take needs, checked as far as is possible for free."""
    settings = load_settings(
        DATA_DIR,
        ELEVENLABS_API_KEY,
        ELEVENLABS_MONTHLY_CREDITS,
        VOICE_MAX_CREDITS_PER_TAKE,
    )
    api_key = settings[ELEVENLABS_API_KEY].get_secret_value()
    # http.client puts an invalid header value into its error message.
    if not all("!" <= character <= "~" for character in api_key):
        raise VoiceError(
            "ELEVENLABS_API_KEY must be printable ASCII characters without spaces"
        )
    return VoiceSettings(
        settings[DATA_DIR],
        api_key,
        settings[ELEVENLABS_MONTHLY_CREDITS],
        settings[VOICE_MAX_CREDITS_PER_TAKE],
    )


def _episode_dir(data_dir: Path, serial: str, episode: str) -> Path:
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", serial):
        raise VoiceError(
            "serial must be lowercase letters, digits and hyphens, "
            "starting with a letter or digit"
        )
    if not re.fullmatch(r"ep-[0-9]{2,}", episode):
        raise VoiceError("episode must be ep- and two or more digits, such as ep-01")
    return data_dir / "serials" / serial / "episodes" / episode


@contextmanager
def _locked_take(settings: VoiceSettings, rows: list[Row]) -> Iterator[_Take]:
    folder = settings.data_dir / LEDGER_FOLDER
    folder.mkdir(exist_ok=True)
    with lock(folder):
        yield _Take(
            folder, rows, settings.max_credits_per_take, settings.monthly_credits
        )


@dataclass(frozen=True)
class Quote:
    """What a take would buy now."""

    rows: frozenset[str]  # the keys of every spoken row
    to_buy: frozenset[str]
    credits: int  # the estimate for `to_buy`
    take_credits: int  # the whole take, saved rows included
    unresolved: tuple[int, ...]  # the lines of rows that may have been paid for
    max_credits_per_take: int
    monthly_credits: int


def quote_voice(serial: str, episode: str) -> Quote:
    """Say what `voice` would buy, without paying anything."""
    settings = load_voice_settings()
    rows = read_lines(_episode_dir(settings.data_dir, serial, episode) / "lines.json")
    with _locked_take(settings, rows) as take:
        return Quote(
            rows=frozenset(take.rows),
            to_buy=frozenset(take.missing()),
            credits=take.credits_to_buy(),
            take_credits=take.total_credits(),
            unresolved=tuple(take.rows[key].line for key in take.unresolved()),
            max_credits_per_take=take.max_credits,
            monthly_credits=take.monthly,
        )


@dataclass(frozen=True)
class Spent:
    credits: int
    estimated: int  # the part of `credits` that no reported cost confirms


def spent_credits(
    data_dir: Path, lines: Path, rows: AbstractSet[str], since: datetime
) -> Spent:
    """Credits of requests since `since` for `rows` and for the rows in `lines`."""
    try:
        rows = set(rows) | {_key(row) for row in read_lines(lines) if row.spoken}
    except VoiceError:
        pass  # no usable lines.json yet: only the rows already known count
    folder = data_dir / LEDGER_FOLDER
    folder.mkdir(exist_ok=True)
    with lock(folder):
        requests = Ledger(folder / LEDGER_FILE).requests_since(rows, since)
    return Spent(
        sum(request.counted for request in requests),
        sum(request.counted for request in requests if request.estimated),
    )


def buy_take(serial: str, episode: str, rebuy: AbstractSet[str]) -> None:
    """Like `voice`, for a caller that approves resends request by request.

    A row that may already have been paid for is sent again only when `rebuy`
    names every such request; otherwise `Unresolved` is raised with all of them,
    also when the request that left the row unresolved was made by this call.
    """
    settings = load_voice_settings()
    episode_dir = _episode_dir(settings.data_dir, serial, episode)
    rows = read_lines(episode_dir / "lines.json")

    with _locked_take(settings, rows) as take:
        take.ledger.require_approval(take.missing(), rebuy)
        try:
            take.buy(settings.api_key, resend=True)
        except (VoiceError, OSError):
            take.ledger.require_approval(take.missing(), rebuy)
            raise
        _write(episode_dir / "public", _outputs(rows, take.speech))


def voice(
    serial: str, episode: str, resend: bool, approved: AbstractSet[str] | None = None
) -> Result:
    """Buy the missing rows and write the episode's voice files.

    With `approved`, nothing is bought unless every row to buy is one of those
    keys from a `Quote`.
    """
    settings = load_voice_settings()
    episode_dir = _episode_dir(settings.data_dir, serial, episode)
    rows = read_lines(episode_dir / "lines.json")

    with _locked_take(settings, rows) as take:
        if approved is not None and not set(take.missing()) <= approved:
            raise VoiceError(
                "lines.json changed after the estimate was shown; nothing was bought"
            )
        try:
            take.buy(settings.api_key, resend)
            _write(episode_dir / "public", _outputs(rows, take.speech))
        except (VoiceError, OSError) as error:
            spent = take.credits + take.in_flight
            if not spent:
                raise
            message = (
                f"{error.strerror}: {error.filename}"
                if isinstance(error, OSError)
                else str(error)
            )
            raise VoiceError(
                f"{message}. This run has spent or may have spent {spent} credits"
            ) from None
    reused = sum(row.spoken for row in rows) - take.requests
    return Result(episode_dir / "public", take.credits, reused)

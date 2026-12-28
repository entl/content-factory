"""`content-factory voice`: an episode's voice track and word timings."""

import hashlib
import json
import os
import re
from dataclasses import dataclass
from pathlib import Path

from content_factory import elevenlabs
from content_factory.errors import VoiceError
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


def _temporary(path: Path, data: bytes) -> Path:
    temporary = path.with_name(f"{path.name}.tmp")
    with open(temporary, "wb") as file:
        file.write(data)
        file.flush()
        os.fsync(file.fileno())
    return temporary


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

    def _check_credits(self) -> None:
        total = to_buy = 0
        for key, row in self.rows.items():
            if key in self.speech:
                recorded = self.ledger.bought_credits(key)
                total += len(row.text) if recorded is None else recorded
            else:
                total += len(row.text)
                to_buy += len(row.text)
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
        missing = [key for key in self.rows if key not in self.speech]
        unresolved = [key for key in missing if self.ledger.may_be_paid(key)]
        if unresolved and not resend:
            names = ", ".join(f"rows[{self.rows[key].line}]" for key in unresolved)
            raise VoiceError(
                f"unresolved: {names} may already have been paid for, but no usable "
                "response is saved. Run again with --resend to send again"
            )
        for key in missing:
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

        saved = self._saved(key)
        _temporary(saved, reply.body).replace(saved)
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
    written = [
        (_temporary(folder / name, data), folder / name) for name, data in files.items()
    ]
    for temporary, path in written:
        temporary.replace(path)


def voice(serial: str, episode: str, resend: bool) -> Result:
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", serial):
        raise VoiceError(
            "serial must be lowercase letters, digits and hyphens, "
            "starting with a letter or digit"
        )
    if not re.fullmatch(r"ep-[0-9]{2,}", episode):
        raise VoiceError("episode must be ep- and two or more digits, such as ep-01")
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

    data_dir = settings[DATA_DIR]
    episode_dir = data_dir / "serials" / serial / "episodes" / episode
    rows = read_lines(episode_dir / "lines.json")

    folder = data_dir / LEDGER_FOLDER
    folder.mkdir(exist_ok=True)
    with lock(folder):
        take = _Take(
            folder,
            rows,
            settings[VOICE_MAX_CREDITS_PER_TAKE],
            settings[ELEVENLABS_MONTHLY_CREDITS],
        )
        try:
            take.buy(api_key, resend)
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

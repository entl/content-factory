"""One ElevenLabs request, speech or sound effect, and what speech holds."""

import base64
import json
import math
import re
import ssl
from dataclasses import dataclass
from http.client import HTTPException, HTTPResponse, HTTPSConnection

from content_factory import mp3

HOST = "api.elevenlabs.io"
MODEL = "eleven_v4"
# v2 is removed on 2027-03-01.
SOUND_MODEL = "eleven_text_to_sound_v3"
SOUND_FORMAT = "mp3_44100_128"
TIMEOUT_SECONDS = 300
# Text in square brackets directs the delivery, such as [whispers]; it is not
# a spoken word.
AUDIO_TAG = re.compile(r"\[[^\[\]]*\]")

# What became of a request, as the ledger records it.
BOUGHT = "bought"
NOT_SENT = "not sent"
REJECTED = "rejected"
UNKNOWN = "unknown"


@dataclass(frozen=True)
class Reply:
    outcome: str
    cost: int | None = None  # the `character-cost` header, if valid
    body: bytes = b""  # when bought
    problem: str = ""  # when not bought; safe to show


@dataclass(frozen=True)
class Word:
    text: str
    start: float
    end: float


@dataclass(frozen=True)
class Speech:
    audio: mp3.Audio
    words: tuple[Word, ...]


def is_api_key(value: str) -> bool:
    """Whether it can be sent: http.client puts an invalid one into its errors."""
    return all("!" <= character <= "~" for character in value)


def _cost(value: str | None) -> int | None:
    digits = (value or "").strip()
    return int(digits) if digits.isascii() and digits.isdigit() else None


def _refusal(response: HTTPResponse) -> str:
    """The status and the API's `detail.status`. The rest of the body is not shown."""
    shown = f"HTTP {response.status}"
    try:
        status = json.loads(response.read())["detail"]["status"]
    except (OSError, HTTPException, ValueError, KeyError, TypeError, RecursionError):
        # The status line alone already says that it was rejected.
        return shown
    if isinstance(status, str) and re.fullmatch(r"[a-z_]+", status):
        return f"{shown} {status}"
    return shown


def request_speech(api_key: str, voice_id: str, text: str) -> Reply:
    """Send one request, once. Errors are returned, never raised."""
    return _post(
        api_key,
        f"/v1/text-to-speech/{voice_id}/with-timestamps?output_format=mp3_44100_128",
        {"text": text, "model_id": MODEL},
    )


def request_sound(api_key: str, prompt: str, seconds: float) -> Reply:
    """Send one sound effect request, once. Errors are returned, never raised."""
    return _post(
        api_key,
        f"/v1/sound-generation?output_format={SOUND_FORMAT}",
        {"text": prompt, "duration_seconds": seconds, "model_id": SOUND_MODEL},
    )


def _post(api_key: str, path: str, payload: dict[str, object]) -> Reply:
    connection = HTTPSConnection(
        HOST, timeout=TIMEOUT_SECONDS, context=ssl.create_default_context()
    )
    cost = None
    try:
        try:
            # On its own, so that a failure here is known not to be charged.
            connection.connect()
        except Exception as error:  # noqa: BLE001
            return Reply(NOT_SENT, problem=type(error).__name__)
        try:
            connection.request(
                "POST",
                path,
                body=json.dumps(payload).encode(),
                headers={"xi-api-key": api_key, "Content-Type": "application/json"},
            )
            response = connection.getresponse()
            cost = _cost(response.getheader("character-cost"))
            status = response.status
            if 200 <= status < 300:
                return Reply(BOUGHT, cost, body=response.read())
            if 400 <= status < 500 and status != 408:
                return Reply(REJECTED, cost, problem=_refusal(response))
            return Reply(UNKNOWN, cost, problem=f"HTTP {status}")
        except Exception as error:  # noqa: BLE001
            # The message could hold anything, so only its type is named.
            return Reply(UNKNOWN, cost, problem=type(error).__name__)
    finally:
        connection.close()


def _seconds(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise TypeError("a time that is not a number")
    seconds = float(value)
    if not math.isfinite(seconds) or seconds < 0:
        raise ValueError("a time that is negative or not finite")
    return seconds


def _words(alignment: object) -> tuple[Word, ...]:
    """The runs of characters outside audio tags and whitespace, with their times."""
    if not isinstance(alignment, dict):
        raise TypeError("no alignment")
    lists = [
        alignment.get(name)
        for name in (
            "characters",
            "character_start_times_seconds",
            "character_end_times_seconds",
        )
    ]
    characters, starts, ends = lists
    if not (
        isinstance(characters, list)
        and isinstance(starts, list)
        and isinstance(ends, list)
        and len(characters) == len(starts) == len(ends)
    ):
        raise ValueError("alignment lists that are missing or of different lengths")
    if not all(isinstance(character, str) for character in characters):
        raise TypeError("a character that is not a string")
    # A tag becomes spaces, so it also ends the word before it.
    shown = AUDIO_TAG.sub(lambda tag: " " * len(tag[0]), "".join(characters))

    words: list[Word] = []
    text, first, last = "", 0.0, 0.0
    position = 0
    for element, start, end in zip(characters, starts, ends, strict=True):
        character = shown[position : position + len(element)]
        position += len(element)
        start, end = _seconds(start), _seconds(end)
        if character.isspace():
            if text:
                words.append(Word(text, first, last))
                text = ""
            continue
        if not text:
            first = start
        text += character
        last = end
    if text:
        words.append(Word(text, first, last))
    if not words:
        raise ValueError("no word")
    if any(word.end < word.start for word in words):
        raise ValueError("a word that ends before it starts")
    for word in words:
        word.text.encode()  # a lone surrogate cannot be written out
    return tuple(words)


def read_speech(body: bytes) -> Speech | None:
    """The audio and words of a response body, or None if it is not usable."""
    try:
        response = json.loads(body)
        audio = base64.b64decode(response["audio_base64"], validate=True)
        return Speech(mp3.parse(audio), _words(response["alignment"]))
    except (ValueError, TypeError, KeyError, OverflowError, RecursionError):
        return None

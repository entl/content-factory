"""Fake ElevenLabs (speech and sound effects) and Freesound connections."""

import io
import json
import wave
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest
from test_voice import frame, response_body

from content_factory import elevenlabs, freesound

ELEVENLABS_KEY = "sk_DISTINCTIVE-fake-eleven-55102"
FREESOUND_KEY = "fs_DISTINCTIVE-fake-sound-70331"
CC0 = "Creative Commons 0"
TITLE, AUTHOR = "STRANGER-TITLE-MARKER", "STRANGER-AUTHOR-MARKER"


def mp3(fill: int = 0) -> bytes:
    return frame(fill) * 40


def wav(seconds: float = 0.1) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(8000)
        file.writeframes(b"\x00\x01" * int(8000 * seconds))
    return buffer.getvalue()


@dataclass
class Reply:
    status: int = 200
    body: bytes | None = None
    headers: dict[str, str] = field(default_factory=dict)
    error: Exception | None = None  # raised while waiting for the answer


class Response:
    def __init__(self, reply: Reply, body: bytes) -> None:
        self.status = reply.status
        self._reply = reply
        self._body = body

    def getheader(self, name: str) -> str | None:
        return self._reply.headers.get(name)

    def read(self, limit: int | None = None) -> bytes:
        return self._body if limit is None else self._body[:limit]


@dataclass
class Eleven:
    """Answers are used in order, then every request succeeds."""

    speech: list[str] = field(default_factory=list)
    sounds: list[dict[str, Any]] = field(default_factory=list)
    speech_replies: list[Reply] = field(default_factory=list)
    sound_replies: list[Reply] = field(default_factory=list)
    on_request: Callable[[], None] = lambda: None

    def __call__(self, host: str, **kwargs: Any) -> "ElevenConnection":
        assert host == "api.elevenlabs.io"
        return ElevenConnection(self)


class ElevenConnection:
    def __init__(self, fake: Eleven) -> None:
        self._fake = fake
        self._reply = Reply()
        self._default = b""

    def connect(self) -> None:
        pass

    def request(
        self, method: str, path: str, body: bytes, headers: dict[str, str]
    ) -> None:
        assert method == "POST" and headers["xi-api-key"] == ELEVENLABS_KEY
        sent = json.loads(body)
        if path.startswith("/v1/sound-generation"):
            queue = self._fake.sound_replies
            self._fake.sounds.append(sent)
            self._default = mp3(len(self._fake.sounds))
        else:
            queue = self._fake.speech_replies
            self._fake.speech.append(sent["text"])
            self._default = response_body(sent["text"])
        self._reply = queue.pop(0) if queue else Reply()
        self._fake.on_request()

    def getresponse(self) -> Response:
        if self._reply.error:
            raise self._reply.error
        body = self._default if self._reply.body is None else self._reply.body
        return Response(self._reply, body)

    def close(self) -> None:
        pass


def found(
    number: int = 7,
    *,
    licence: str = CC0,
    duration: float = 2.0,
    url: str = "https://cdn.freesound.org/previews/7.mp3",
) -> dict[str, Any]:
    return {
        "id": number,
        "license": licence,
        "duration": duration,
        "previews": {"preview-hq-mp3": url},
        "name": TITLE,
        "username": AUTHOR,
        "description": TITLE,
    }


@dataclass
class Sounds:
    """Freesound: what a search finds, and what a download gives."""

    results: dict[str, list[dict[str, Any]]] = field(default_factory=dict)  # by query
    search_reply: Reply = field(default_factory=Reply)
    download_reply: Reply = field(default_factory=Reply)
    requests: list[tuple[str, str, dict[str, str]]] = field(default_factory=list)

    def __call__(self, host: str, **kwargs: Any) -> "SoundConnection":
        assert kwargs["timeout"] > 0 and kwargs["context"].check_hostname
        return SoundConnection(self, host)

    @property
    def searches(self) -> list[dict[str, list[str]]]:
        return [
            parse_qs(urlsplit(path).query)
            for _, path, _ in self.requests
            if path.startswith("/apiv2/")
        ]

    @property
    def downloads(self) -> list[tuple[str, str, dict[str, str]]]:
        return [each for each in self.requests if not each[1].startswith("/apiv2/")]


class SoundConnection:
    def __init__(self, fake: Sounds, host: str) -> None:
        self._fake = fake
        self._host = host
        self._path = ""

    def request(self, method: str, path: str, headers: dict[str, str]) -> None:
        assert method == "GET"
        self._path = path
        self._fake.requests.append((self._host, path, headers))

    def getresponse(self) -> Response:
        if self._path.startswith("/apiv2/"):
            reply = self._fake.search_reply
            (query,) = parse_qs(urlsplit(self._path).query)["query"]
            results = self._fake.results.get(query, [])
            body = json.dumps({"results": results}).encode()
        else:
            reply, body = self._fake.download_reply, mp3(99)
        if reply.error:
            raise reply.error
        return Response(reply, body if reply.body is None else reply.body)

    def close(self) -> None:
        pass


def connect(
    monkeypatch: pytest.MonkeyPatch, *, data_dir: str, month: int = 100_000
) -> tuple[Eleven, Sounds]:
    """Set the settings of a take and of bought sounds, with both services faked."""
    monkeypatch.setenv("DATA_DIR", data_dir)
    monkeypatch.setenv("ELEVENLABS_API_KEY", ELEVENLABS_KEY)
    monkeypatch.setenv("ELEVENLABS_MONTHLY_CREDITS", str(month))
    monkeypatch.setenv("VOICE_MAX_CREDITS_PER_TAKE", "1000")
    monkeypatch.setenv("SFX_MAX_CREDITS_PER_EPISODE", "10000")
    monkeypatch.setenv("FREESOUND_API_KEY", FREESOUND_KEY)
    eleven, sounds = Eleven(), Sounds()
    monkeypatch.setattr(elevenlabs, "HTTPSConnection", eleven)
    monkeypatch.setattr(freesound, "HTTPSConnection", sounds)
    return eleven, sounds

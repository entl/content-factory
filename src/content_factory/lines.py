"""An episode's lines.json (docs/voice.md)."""

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import TypeGuard

from content_factory.elevenlabs import AUDIO_TAG
from content_factory.errors import VoiceError

SPOKEN = ("VO", "LINE")
CUES = ("SFX", "MUSIC")
MAX_TEXT = 100_000


@dataclass(frozen=True)
class Row:
    line: int  # the index in `rows`, from 0
    type: str
    text: str
    speaker: str = ""  # spoken rows only
    voice_id: str = ""  # spoken rows only

    @property
    def spoken(self) -> bool:
        return self.type in SPOKEN


def _is_text(value: object) -> TypeGuard[str]:
    """A string that is not blank and can be written as UTF-8."""
    if not isinstance(value, str) or not value.strip():
        return False
    try:
        value.encode()
    except UnicodeEncodeError:  # a lone surrogate, such as "\ud800"
        return False
    return True


def is_voice_id(value: object) -> TypeGuard[str]:
    return isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9]+", value) is not None


def _row(path: Path, line: int, row: object, voices: dict[str, object]) -> Row:
    where = f"{path}: rows[{line}]"
    if not isinstance(row, dict):
        raise VoiceError(f"{where} is not an object")
    kind, text = row.get("type"), row.get("text")
    if kind not in (*SPOKEN, *CUES):
        raise VoiceError(f"{where} has an unknown type: use VO, LINE, SFX or MUSIC")
    if not _is_text(text):
        raise VoiceError(f"{where}: text is missing, blank or not valid Unicode")
    if kind in CUES:
        return Row(line, kind, text)
    speaker = row.get("speaker")
    if not _is_text(speaker):
        raise VoiceError(f"{where} has no speaker")
    voice_id = voices.get(speaker)
    if voice_id is None or voice_id == "":
        raise VoiceError(f"{where}: speaker {speaker!r} has no voice ID in voices")
    if not is_voice_id(voice_id):
        raise VoiceError(
            f"{where}: the voice ID of speaker {speaker!r} must be only ASCII "
            "letters and digits"
        )
    if len(text) > MAX_TEXT:
        raise VoiceError(f"{where}: text is over {MAX_TEXT} characters")
    if not AUDIO_TAG.sub(" ", text).strip():
        raise VoiceError(f"{where}: text has only [audio tags], so no word to speak")
    return Row(line, kind, text, speaker, voice_id)


def read_lines(path: Path) -> list[Row]:
    """Read and validate every row of lines.json."""
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        raise VoiceError(f"{path} does not exist") from None
    return parse_lines(path, raw)


def parse_lines(path: Path, raw: bytes) -> list[Row]:
    """The rows of this content; `path` only names it in errors."""
    try:
        document = json.loads(raw.decode("utf-8-sig"))
    except (ValueError, RecursionError):
        raise VoiceError(f"{path} is not valid UTF-8 JSON") from None
    if not (
        isinstance(document, dict)
        and isinstance(voices := document.get("voices"), dict)
        and isinstance(items := document.get("rows"), list)
    ):
        raise VoiceError(f'{path} must hold an object "voices" and a list "rows"')
    rows = [_row(path, line, item, voices) for line, item in enumerate(items)]
    if not any(row.spoken for row in rows):
        raise VoiceError(f"{path} has no VO or LINE row")
    return rows

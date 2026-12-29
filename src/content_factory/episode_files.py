"""The inputs of a rendered episode, described in `docs/episode-files.md`."""

import json
import math
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

VIDEO = "out/episode.mp4"
VOICE = "public/voice.mp3"
WORDS = "public/words.json"
CAPTIONS = "public/captions.json"
SHOTS = "public/shots.json"

# The formats of the two files the animator writes, as told to a role.
CUE_FORMATS = (
    "captions.json is an array of "
    '{"start": <seconds>, "end": <seconds>, "text": <spoken words>} and '
    'shots.json an array of {"id": <text>, "start": <seconds>, "end": <seconds>}.'
)


class InputError(Exception):
    """An input is missing, unreadable or invalid. The message names it."""


@dataclass(frozen=True)
class Word:
    word: str
    start: float
    end: float
    line: int
    speaker: str


@dataclass(frozen=True)
class Caption:
    start: float
    end: float
    text: str


@dataclass(frozen=True)
class Shot:
    id: str
    start: float
    end: float


def find_input(episode: Path, name: str) -> Path:
    path = episode / name
    if not path.exists():
        raise InputError(f"{name} is missing")
    if not path.is_file():
        raise InputError(f"{name} is not a file")
    return path


def _string(item: dict[str, Any], field: str) -> str:
    value = item.get(field)
    if not isinstance(value, str):
        raise TypeError(f'"{field}" must be a string')
    # A lone surrogate is legal in JSON but cannot be written to a report.
    value.encode("utf-8")
    return value


def _number(item: dict[str, Any], field: str) -> float:
    value = item.get(field)
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise TypeError(f'"{field}" must be a number')
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f'"{field}" must be finite')
    return number


def _integer(item: dict[str, Any], field: str) -> int:
    value = item.get(field)
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f'"{field}" must be an integer')
    return value


def _times(item: dict[str, Any]) -> tuple[float, float]:
    start = _number(item, "start")
    end = _number(item, "end")
    if not 0 <= start <= end:
        raise ValueError('times must satisfy 0 <= "start" <= "end"')
    return start, end


def _load[T](episode: Path, name: str, parse: Callable[[dict[str, Any]], T]) -> list[T]:
    path = find_input(episode, name)
    try:
        data = json.loads(path.read_bytes().decode("utf-8"))
        if not isinstance(data, list):
            raise TypeError("the top level must be an array")
        entries = []
        for number, item in enumerate(data, start=1):
            if not isinstance(item, dict):
                raise TypeError(f"entry {number} must be an object")
            try:
                entries.append(parse(item))
            except (TypeError, ValueError, OverflowError) as error:
                raise ValueError(f"entry {number}: {error}") from None
    except OSError as error:
        raise InputError(f"{name} is unreadable: {error.strerror}") from None
    except (TypeError, ValueError, RecursionError) as error:
        raise InputError(f"{name} is invalid: {error}") from None
    return entries


def _word(item: dict[str, Any]) -> Word:
    start, end = _times(item)
    return Word(
        _string(item, "word"),
        start,
        end,
        _integer(item, "line"),
        _string(item, "speaker"),
    )


def _caption(item: dict[str, Any]) -> Caption:
    return Caption(*_times(item), _string(item, "text"))


def _shot(item: dict[str, Any]) -> Shot:
    return Shot(_string(item, "id"), *_times(item))


def load_words(episode: Path) -> list[Word]:
    words = _load(episode, WORDS, _word)
    if not words:
        raise InputError(f"{WORDS} is invalid: it is empty")
    return words


def load_captions(episode: Path) -> list[Caption]:
    return _load(episode, CAPTIONS, _caption)


def load_shots(episode: Path) -> list[Shot]:
    shots = _load(episode, SHOTS, _shot)
    if not shots:
        raise InputError(f"{SHOTS} is invalid: it is empty")
    return shots

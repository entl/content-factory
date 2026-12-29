"""What a client may send."""

from content_factory.pipeline.submission import is_slug

__all__ = ["InvalidInput", "clean_text", "is_episode_number", "is_id", "is_slug"]

MAX_TEXT = 4000
_MAX_BIGINT = 2**63 - 1
_MAX_INTEGER = 2**31 - 1


class InvalidInput(Exception):
    """The request says something that cannot be taken. The message says what."""


def is_id(number: int) -> bool:
    """Whether the database can be asked for it."""
    return 0 < number <= _MAX_BIGINT


def is_episode_number(number: int) -> bool:
    return 0 < number <= _MAX_INTEGER


def clean_text(text: str, name: str) -> str:
    """Trimmed, with LF line endings, and fit to be stored."""
    cleaned = text.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not cleaned:
        raise InvalidInput(f"{name} is blank")
    if len(cleaned) > MAX_TEXT:
        raise InvalidInput(f"{name} is longer than {MAX_TEXT} characters")
    # JSON can carry half of a surrogate pair, which no file or database takes.
    if "\0" in cleaned or any("\ud800" <= each <= "\udfff" for each in cleaned):
        raise InvalidInput(f"{name} holds a character that cannot be stored")
    return cleaned

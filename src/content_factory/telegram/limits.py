"""Telegram's length limits, which count UTF-16 units."""

MESSAGE_UNITS = 4096
CAPTION_UNITS = 1024
_ELLIPSIS = "…"


def units(text: str) -> int:
    return len(text.encode("utf-16-le")) // 2


def _fitting(text: str, limit: int) -> int:
    """How many characters from the start fit, never half of a surrogate pair."""
    used = 0
    for index, character in enumerate(text):
        used += units(character)
        if used > limit:
            return index
    return len(text)


def shorten(text: str, limit: int) -> str:
    if units(text) <= limit:
        return text
    return text[: _fitting(text, limit - units(_ELLIPSIS))] + _ELLIPSIS


def split(text: str, limit: int = MESSAGE_UNITS) -> list[str]:
    """Pieces that fit, cut after a line break where one leaves a piece half full.

    A piece of nothing but white space is left out: Telegram refuses it.
    """
    pieces = []
    while text:
        end = _fitting(text, limit)
        if end < len(text):
            line_end = text.rfind("\n", 0, end)
            # An earlier one would waste most of a message.
            if line_end >= end // 2:
                end = line_end + 1
        pieces.append(text[:end])
        text = text[end:]
    return [piece for piece in pieces if piece.strip()]


def split_under(heading: str, text: str) -> list[str]:
    """Messages that hold `text` between them, each one starting with `heading`."""
    pieces = split(text, MESSAGE_UNITS - units(heading))
    return [heading + piece for piece in pieces or [""]]

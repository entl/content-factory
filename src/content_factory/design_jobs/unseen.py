"""Characters a person who reads a text does not see, but a role would be given.

Web-written text reaches the kit builder only after the owner could read all of
it, so it must not hold any.
"""

import unicodedata

_LAYOUT = "\n\r\t"
# Control, format, private use, unassigned, surrogate, line and paragraph breaks.
_CATEGORIES = frozenset({"Cc", "Cf", "Co", "Cn", "Cs", "Zl", "Zp"})
# Shown blank or not at all, though their category says otherwise.
_BLANK = (
    (0x034F, 0x034F),  # combining grapheme joiner
    (0x115F, 0x1160),  # Hangul fillers
    (0x17B4, 0x17B5),  # Khmer inherent vowels
    (0x180B, 0x180F),  # Mongolian variation selectors
    (0x2800, 0x2800),  # blank Braille pattern
    (0x3164, 0x3164),  # Hangul filler
    (0xFE00, 0xFE0F),  # variation selectors
    (0xFFA0, 0xFFA0),  # halfwidth Hangul filler
    (0xE0100, 0xE01EF),  # more variation selectors
)


def holds_unseen(text: str) -> bool:
    return any(_is_unseen(character) for character in text)


def _is_unseen(character: str) -> bool:
    if character in _LAYOUT:
        return False
    if unicodedata.category(character) in _CATEGORIES:
        return True
    return any(first <= ord(character) <= last for first, last in _BLANK)

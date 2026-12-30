"""Whether a new idea repeats an earlier one, judged by its words."""

from content_factory.trends.errors import InvalidTrend
from content_factory.trends.identity import identity

SIGNIFICANT_LENGTH = 4  # characters a word needs to count
MIN_SHARED_WORDS = 3
MIN_SHARED_PERCENT = 60  # of the smaller set of significant words


def too_close(inspiration: str, earlier: str) -> bool:
    """`inspiration` of a new idea against the whole text of an earlier one."""
    new, old = _normalised(inspiration), _normalised(earlier)
    if new and new == old:
        return True
    new_words, old_words = _significant(new), _significant(old)
    shared = len(new_words & old_words)
    smaller = min(len(new_words), len(old_words))
    return shared >= MIN_SHARED_WORDS and shared * 100 >= smaller * MIN_SHARED_PERCENT


def _normalised(text: str) -> str:
    try:
        return identity(text)
    except InvalidTrend:  # no letter or number in it
        return ""


def _significant(normalised: str) -> set[str]:
    return {word for word in normalised.split() if len(word) >= SIGNIFICANT_LENGTH}

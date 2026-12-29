"""Which trend a name means, and the file that holds it."""

import unicodedata

from content_factory.slugs import readable_slug
from content_factory.trends.errors import InvalidTrend


def identity(name: str) -> str:
    """The same for names that differ only in case, spacing or punctuation."""
    folded = unicodedata.normalize("NFKC", name).casefold()
    # Letters, marks and numbers make a name; everything else only separates.
    kept = "".join(c if unicodedata.category(c)[0] in "LMN" else " " for c in folded)
    words = " ".join(kept.split())
    if not words:
        raise InvalidTrend("the name has no letter or number")
    return words


def file_name(name: str) -> str:
    return f"{readable_slug(identity(name), fallback='trend')}.md"

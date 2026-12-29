"""Names for files and folders, made from text of any kind."""

import hashlib
import re

_WORDS_LENGTH = 32


def readable_slug(text: str, fallback: str) -> str:
    """A safe name, the same for the same text: some of its words and a digest.

    `fallback` stands for the words of a text without Latin letters or digits.
    """
    digest = hashlib.sha256(text.encode(errors="surrogatepass")).hexdigest()
    words = "-".join(re.findall(r"[a-z0-9]+", text.lower()))
    readable = words[:_WORDS_LENGTH].strip("-") or fallback
    return f"{readable}-{digest[:10]}"

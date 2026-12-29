"""Telling a path that only goes downwards from one that may lead elsewhere."""


def is_plain(path: str) -> bool:
    """A path downwards, written one way only."""
    # A colon names a drive or, on Windows, another data stream of a file.
    if any(character in path for character in "\\:\0"):
        return False
    return all(segment not in ("", ".", "..") for segment in path.split("/"))

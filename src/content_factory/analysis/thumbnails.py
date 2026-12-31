"""The public thumbnails of videos, for the researcher and the proposed designs.

No video is downloaded. Every address is built here from a checked video id of a
known host; none is taken as it is from collected text or a role's result.
"""

import logging
import re
from urllib.parse import parse_qs, urlsplit

from content_factory.collection.ports import Fetch, SourceError
from content_factory.design_library.errors import InvalidDesign
from content_factory.design_library.images import picture_suffix

HOST = "i.ytimg.com"
MAX_BYTES = 500_000
_VIDEO_ID = re.compile(r"[A-Za-z0-9_-]{11}")
_WATCH_HOSTS = frozenset({"youtube.com", "www.youtube.com", "m.youtube.com"})

_log = logging.getLogger(__name__)


def video_id(address: str) -> str | None:
    """The id of the YouTube video at the address, or None."""
    try:
        parts = urlsplit(address)
    except ValueError:
        return None
    if parts.scheme not in ("http", "https"):
        return None
    found = ""
    if parts.netloc == "youtu.be":
        found = parts.path.removeprefix("/")
    elif parts.netloc in _WATCH_HOSTS:
        if parts.path == "/watch":
            found = parse_qs(parts.query).get("v", [""])[0]
        elif parts.path.startswith("/shorts/"):
            found = parts.path.removeprefix("/shorts/")
    return found if _VIDEO_ID.fullmatch(found) else None


def video_address(identifier: str) -> str:
    return f"https://www.youtube.com/watch?v={identifier}"


class Thumbnails:
    def __init__(self, fetch: Fetch) -> None:
        self._fetch = fetch

    def fetch(self, identifier: str) -> bytes | None:
        """The video's thumbnail, a JPEG, or None when there is none to have."""
        if not _VIDEO_ID.fullmatch(identifier):
            return None
        try:
            content = self._fetch.get(f"/vi/{identifier}/hqdefault.jpg")
            if len(content) > MAX_BYTES or picture_suffix(content) != ".jpg":
                raise SourceError("the thumbnail is too large or no JPEG")
        except (SourceError, InvalidDesign) as error:
            _log.warning("a thumbnail was not fetched: %s", error)
            return None
        return content

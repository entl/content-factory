"""CC0 sounds from Freesound: one search, and the preview of the first that fits.

Only the numeric ID, the licence, the length and the preview address are asked
for, so no text written by a stranger is ever read into the factory.
"""

import json
import ssl
from dataclasses import dataclass
from http.client import HTTPException, HTTPSConnection
from urllib.parse import urlencode, urlsplit

from content_factory.settings import FREESOUND_API_KEY, is_set, load_settings

HOST = "freesound.org"
TIMEOUT_SECONDS = 60
SEARCH_LIMIT = 2_000_000  # bytes
SOUND_LIMIT = 20 * 1024 * 1024  # bytes
_LONGEST_ALWAYS_ALLOWED = 10.0  # seconds
_LENGTH_FACTOR = 4
_CC0 = "Creative Commons 0"
_CC0_URLS = tuple(
    f"{scheme}://creativecommons.org/publicdomain/zero/1.0{end}"
    for scheme in ("http", "https")
    for end in ("", "/")
)


class FreesoundError(Exception):
    """Freesound could not be used. The message never holds the key."""


@dataclass(frozen=True)
class FreeSound:
    number: int
    content: bytes  # the MP3 preview

    @property
    def url(self) -> str:
        return f"https://{HOST}/s/{self.number}/"


def _get(host: str, path: str, headers: dict[str, str], limit: int) -> bytes:
    """The body of a 200 response. A redirect is not followed."""
    connection = HTTPSConnection(
        host, timeout=TIMEOUT_SECONDS, context=ssl.create_default_context()
    )
    try:
        connection.request("GET", path, headers=headers)
        response = connection.getresponse()
        if response.status != 200:
            raise FreesoundError(f"{host} answered HTTP {response.status}")
        length = response.getheader("content-length")
        body = response.read(limit + 1)
    except (OSError, HTTPException, ValueError) as error:
        raise FreesoundError(
            f"the request to {host} failed ({type(error).__name__})"
        ) from None
    finally:
        connection.close()
    if len(body) > limit:
        raise FreesoundError(f"{host} sent more than {limit} bytes")
    if length is not None and length.strip() != str(len(body)):
        raise FreesoundError(f"{host} sent a cut-off response")
    return body


def _download(url: str) -> bytes:
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        raise FreesoundError("a preview address cannot be read") from None
    host = parts.hostname or ""
    if (
        parts.scheme != "https"
        or not (host == HOST or host.endswith(f".{HOST}"))
        or port not in (None, 443)
        or parts.username is not None
    ):
        raise FreesoundError("a preview address is not an HTTPS address of Freesound")
    path = parts.path + (f"?{parts.query}" if parts.query else "")
    # No key: the preview needs none.
    return _get(host, path, {}, SOUND_LIMIT)


def _first_preview(body: bytes, seconds: float) -> tuple[int, str] | None:
    longest = max(_LONGEST_ALWAYS_ALLOWED, _LENGTH_FACTOR * seconds)
    try:
        for result in json.loads(body)["results"]:
            # Checked here too: the search filter is not to be relied on.
            if result["license"] not in (_CC0, *_CC0_URLS):
                continue
            if not seconds <= float(result["duration"]) <= longest:
                continue
            number = result["id"]
            url = result["previews"]["preview-hq-mp3"]
            if type(number) is not int or number <= 0 or not isinstance(url, str):
                raise ValueError("not a sound")
            return number, url
    except (ValueError, TypeError, KeyError, RecursionError):
        raise FreesoundError("the search result cannot be read") from None
    return None


class Freesound:
    def find(self, query: str, seconds: float) -> FreeSound | None:
        """The first CC0 sound of a fitting length, or None when there is none
        or no key is set.
        """
        if not is_set(FREESOUND_API_KEY):
            return None
        key = load_settings(FREESOUND_API_KEY)[FREESOUND_API_KEY].get_secret_value()
        # http.client puts an invalid header value into its error message.
        if not all("!" <= character <= "~" for character in key):
            raise FreesoundError(
                "FREESOUND_API_KEY must be printable ASCII characters without spaces"
            )
        parameters = urlencode(
            {
                "query": query,
                "filter": f'license:"{_CC0}"',
                "fields": "id,license,duration,previews",
                "page_size": 150,
            }
        )
        body = _get(
            HOST,
            f"/apiv2/search/?{parameters}",
            {"Authorization": f"Token {key}"},
            SEARCH_LIMIT,
        )
        found = _first_preview(body, seconds)
        if found is None:
            return None
        number, url = found
        return FreeSound(number, _download(url))

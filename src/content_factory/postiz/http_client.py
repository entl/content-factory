"""The Postiz public API over the standard library's HTTP connection.

Redirects are never followed, so the key goes to no other address.
"""

import json
import re
import ssl
import uuid
from collections.abc import Iterable, Iterator
from datetime import UTC, datetime
from http.client import HTTPConnection, HTTPSConnection
from pathlib import Path
from typing import Any
from urllib.parse import urlencode, urlsplit

from content_factory.postiz.client import Channel, Media, Refused, Unclear
from content_factory.settings import Secret

REQUEST_SECONDS = 30
UPLOAD_SECONDS = 300
_CHUNK = 1024 * 1024
_BASE = "/api/public/v1"
_LOCAL_HOSTS = ("localhost", "127.0.0.1", "::1")
_DEFAULT_PORTS = {"http": 80, "https": 443}

# Constants on purpose: no setting can turn a draft into a public post.
_TIKTOK_INBOX = {
    "__type": "tiktok",
    "content_posting_method": "UPLOAD",
    "privacy_level": "SELF_ONLY",
    "duet": False,
    "stitch": False,
    "comment": False,
    "autoAddMusic": "no",
    "brand_content_toggle": False,
    "brand_organic_toggle": False,
}


def _address(url: str) -> tuple[str, str, int]:
    """The scheme, host and port of a URL that the key may be sent to."""
    problem = (
        "POSTIZ_URL must be an https address, or an http one on this PC, without "
        "user name, password, path, query or fragment"
    )
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        raise ValueError(problem) from None
    host = parts.hostname
    if (
        parts.scheme not in ("http", "https")
        or not host
        # http.client refuses it with an error that quotes the host.
        or any(each.isspace() or not each.isprintable() for each in host)
        or "@" in parts.netloc
        or parts.path not in ("", "/")
        or "?" in url
        or "#" in url
        or (parts.scheme == "http" and host not in _LOCAL_HOSTS)
    ):
        raise ValueError(problem)
    # Always explicit: without one, `http.client` reads the last group of an
    # IPv6 address as the port.
    return parts.scheme, host, _DEFAULT_PORTS[parts.scheme] if port is None else port


def _timestamp(instant: datetime) -> str:
    return instant.astimezone(UTC).isoformat(timespec="seconds")


def _text(value: object) -> str:
    if not isinstance(value, str) or not value:
        raise TypeError("not a non-empty string")
    return value


def _channel(item: Any) -> Channel:
    return Channel(
        id=_text(item["id"]),
        platform=_text(item["identifier"]),
        disabled=bool(item.get("disabled")),
        needs_refresh=bool(item.get("refreshNeeded")),
    )


def _file_parts(boundary: str, video: Path) -> tuple[bytes, bytes]:
    """What goes before and after the file in a multipart body."""
    head = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="file"; filename="{video.name}"\r\n'
        "Content-Type: video/mp4\r\n\r\n"
    ).encode()
    return head, f"\r\n--{boundary}--\r\n".encode()


def _stream(head: bytes, video: Path, tail: bytes) -> Iterator[bytes]:
    yield head
    with video.open("rb") as file:
        while chunk := file.read(_CHUNK):
            yield chunk
    yield tail


class HttpPostizClient:
    def __init__(self, url: str, api_key: Secret) -> None:
        """Raises `ValueError`, which holds neither value."""
        self._scheme, self._host, self._port = _address(url)
        # Anything else could end up in the message of a refused header.
        if not re.fullmatch(r"[!-~]+", api_key.get_secret_value()):
            raise ValueError("POSTIZ_API_KEY must be printable ASCII without spaces")
        self._key = api_key

    def channels(self) -> list[Channel]:
        request = "GET /integrations"
        reply = self._exchange(request, "GET", "/integrations")
        try:
            return [_channel(item) for item in reply]
        except (TypeError, KeyError, AttributeError):
            raise Unclear(request, "an unreadable reply") from None

    def upload_video(self, video: Path) -> Media:
        request = "POST /upload"
        boundary = uuid.uuid4().hex
        head, tail = _file_parts(boundary, video)
        headers = {
            "Content-Type": f"multipart/form-data; boundary={boundary}",
            "Content-Length": str(len(head) + video.stat().st_size + len(tail)),
        }
        reply = self._exchange(
            request,
            "POST",
            "/upload",
            _stream(head, video, tail),
            headers,
            UPLOAD_SECONDS,
        )
        try:
            return Media(_text(reply["id"]), _text(reply["path"]))
        except (TypeError, KeyError):
            raise Unclear(request, "an unreadable reply") from None

    def create_inbox_draft(
        self, channel_id: str, media: Media, caption: str, at: datetime
    ) -> str:
        request = "POST /posts"
        post = {
            "integration": {"id": channel_id},
            "value": [
                {"content": caption, "image": [{"id": media.id, "path": media.path}]}
            ],
            "settings": _TIKTOK_INBOX,
        }
        # "now": a "draft" would stay inside Postiz and never reach TikTok.
        body = {
            "type": "now",
            "date": _timestamp(at),
            "shortLink": False,
            "tags": [],
            "posts": [post],
        }
        reply = self._exchange(
            request,
            "POST",
            "/posts",
            json.dumps(body).encode(),
            {"Content-Type": "application/json"},
        )
        try:
            (created,) = reply
            return _text(created["postId"])
        except (TypeError, KeyError, ValueError):
            raise Unclear(request, "an unexpected reply") from None

    def post_state(self, post_id: str, since: datetime, until: datetime) -> str | None:
        request = "GET /posts"
        query = urlencode(
            {"startDate": _timestamp(since), "endDate": _timestamp(until)}
        )
        reply = self._exchange(request, "GET", f"/posts?{query}")
        try:
            for post in reply["posts"]:
                if post["id"] == post_id:
                    return _text(post["state"])
        except (TypeError, KeyError):
            raise Unclear(request, "an unreadable reply") from None
        return None

    def _exchange(
        self,
        request: str,
        method: str,
        path: str,
        body: bytes | Iterable[bytes] | None = None,
        headers: dict[str, str] | None = None,
        seconds: int | None = None,
    ) -> Any:
        """The parsed body of a 2xx reply."""
        connection = self._connection(seconds or REQUEST_SECONDS)
        try:
            try:
                connection.connect()
            except Exception as error:  # noqa: BLE001 - nothing was sent
                raise Refused(request, type(error).__name__) from None
            try:
                connection.request(
                    method,
                    _BASE + path,
                    body=body,
                    headers={
                        "Authorization": self._key.get_secret_value(),
                        **(headers or {}),
                    },
                )
                response = connection.getresponse()
                status = response.status
                received = response.read()
            except Exception as error:  # noqa: BLE001 - its message is not safe
                raise Unclear(request, type(error).__name__) from None
        finally:
            connection.close()
        if 400 <= status < 500 and status != 408:
            raise Refused(request, f"HTTP {status}")
        if not 200 <= status < 300:
            raise Unclear(request, f"HTTP {status}")
        try:
            return json.loads(received)
        except (ValueError, RecursionError):
            raise Unclear(request, "an unreadable reply") from None

    def _connection(self, seconds: int) -> HTTPConnection:
        if self._scheme == "https":
            context = ssl.create_default_context()
            return HTTPSConnection(
                self._host, self._port, timeout=seconds, context=context
            )
        return HTTPConnection(self._host, self._port, timeout=seconds)

"""One HTTPS request to a source, and the reading of its JSON."""

import json
import ssl
from collections.abc import Callable, Mapping
from http.client import HTTPException, HTTPSConnection
from typing import Any

from content_factory.collection.ports import SourceError

TIMEOUT_SECONDS = 15
ANSWER_LIMIT = 2_000_000  # bytes


class HttpsHost:
    """GET requests to one host. A redirect is not followed."""

    def __init__(
        self, host: str, connect: Callable[..., HTTPSConnection] = HTTPSConnection
    ) -> None:
        self._host = host
        self._connect = connect

    def get(self, path: str, headers: Mapping[str, str] | None = None) -> bytes:
        """The body of a 200 answer. Errors name the host, never the answer."""
        connection = self._connect(
            self._host,
            timeout=TIMEOUT_SECONDS,
            context=ssl.create_default_context(),
        )
        try:
            connection.request("GET", path, headers=dict(headers or {}))
            response = connection.getresponse()
            if response.status != 200:
                raise SourceError(f"{self._host} answered HTTP {response.status}")
            length = response.getheader("content-length")
            body = response.read(ANSWER_LIMIT + 1)
        except (OSError, HTTPException, ValueError) as error:
            raise SourceError(
                f"the request to {self._host} failed ({type(error).__name__})"
            ) from None
        finally:
            connection.close()
        if len(body) > ANSWER_LIMIT:
            raise SourceError(f"{self._host} sent more than {ANSWER_LIMIT} bytes")
        if length is not None and length.strip() != str(len(body)):
            raise SourceError(f"{self._host} sent a cut-off answer")
        return body


def read_json(body: bytes) -> Any:
    try:
        return json.loads(body)
    except (ValueError, RecursionError):
        raise SourceError("the answer is not JSON") from None

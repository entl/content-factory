"""Who may ask, told from the request's headers as the server received them."""

import hmac
from collections.abc import Sequence

from content_factory.settings import Secret

Headers = Sequence[tuple[bytes, bytes]]  # names in lower case
_READS = frozenset({"GET", "HEAD"})
_OWN_NAMES = ("127.0.0.1", "localhost")


def _values(headers: Headers, name: bytes) -> list[bytes]:
    return [value for each, value in headers if each == name]


class OwnOrigin:
    """Refuses what a foreign page can make a browser send."""

    def __init__(self, port: int) -> None:
        self._hosts = {f"{name}:{port}".encode() for name in _OWN_NAMES}
        self._origins = {b"http://" + host for host in self._hosts}

    def refusal(self, headers: Headers) -> int | None:
        """The status to refuse the request with, or None to let it through."""
        hosts = _values(headers, b"host")
        if len(hosts) != 1 or hosts[0] not in self._hosts:
            return 403
        if any(each not in self._origins for each in _values(headers, b"origin")):
            return 403
        # A foreign page that embeds media sends no Origin, but sends this.
        sites = _values(headers, b"sec-fetch-site")
        if any(each not in (b"same-origin", b"none") for each in sites):
            return 403
        return None


class OwnerOnlyWrites:
    """Lets only the holder of the owner secret change anything."""

    def __init__(self, secret: Secret | None) -> None:
        self._expected = (
            None if secret is None else f"Bearer {secret.get_secret_value()}".encode()
        )

    def refusal(self, method: str, headers: Headers) -> int | None:
        if method in _READS:
            return None
        if self._expected is None:
            return 403
        given = _values(headers, b"authorization")
        # Takes the same time wherever the two differ.
        if len(given) != 1 or not hmac.compare_digest(given[0], self._expected):
            return 401
        return None

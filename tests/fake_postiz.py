"""A Postiz public API on 127.0.0.1, for the tests of the publisher.

The network guard of `conftest.py` stays on for every other address.
"""

import json
import socket
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import urlsplit

import pytest

# Taken when the tests are collected, before the guard replaces them.
_CONNECT = socket.socket.connect
_GETADDRINFO = socket.getaddrinfo

TIKTOK = {"id": "channel-1", "identifier": "tiktok", "disabled": False}


@dataclass(frozen=True)
class Reply:
    status: int
    body: Any = None  # bytes as they are, anything else as JSON
    location: str = ""


DROP = "drop"  # close the connection without a reply
HANG = "hang"  # reply nothing for longer than the client waits


@dataclass(frozen=True)
class Request:
    method: str
    path: str  # without the query
    headers: dict[str, str]
    body: bytes


@dataclass
class FakePostiz:
    channels: list[dict[str, Any]] = field(default_factory=lambda: [dict(TIKTOK)])
    # By "METHOD /path": what to answer instead of succeeding, used up one by one.
    replies: dict[str, list[Reply | str]] = field(default_factory=dict)
    # The states the next status requests see; the last one stays.
    states: list[str] = field(default_factory=lambda: ["PUBLISHED"])
    stop_after_upload: bool = False
    requests: list[Request] = field(default_factory=list)
    url: str = ""

    def __post_init__(self) -> None:
        self._created: list[str] = []

    def received(self, request: str) -> list[Request]:
        return [
            each for each in self.requests if f"{each.method} {each.path}" == request
        ]

    def video(self) -> bytes:
        """The file of the only upload."""
        (upload,) = self.received("POST /upload")
        boundary = upload.headers["Content-Type"].partition("boundary=")[2]
        content = upload.body.partition(b"\r\n\r\n")[2]
        return content.removesuffix(f"\r\n--{boundary}--\r\n".encode())

    def post_bodies(self) -> list[Any]:
        return [json.loads(each.body) for each in self.received("POST /posts")]

    def answer(self, request: Request) -> Reply | str:
        self.requests.append(request)
        name = f"{request.method} {request.path}"
        if queued := self.replies.get(name):
            return queued.pop(0)
        if name == "GET /integrations":
            return Reply(200, self.channels)
        if name == "POST /upload":
            path = f"{self.url}/uploads/file.mp4"
            return Reply(201, {"id": "media-1", "path": path})
        if name == "POST /posts":
            self._created.append(f"post-{len(self._created) + 1}")
            post = {"postId": self._created[-1], "integration": "channel-1"}
            return Reply(201, [post])
        if name == "GET /posts":
            state = self.states.pop(0) if len(self.states) > 1 else self.states[0]
            posts = [{"id": each, "state": state} for each in self._created]
            return Reply(200, {"posts": posts})
        return Reply(404)


class _Handler(BaseHTTPRequestHandler):
    server: "_Server"

    def do_GET(self) -> None:
        self._serve()

    def do_POST(self) -> None:
        self._serve()

    def _serve(self) -> None:
        fake = self.server.fake
        length = int(self.headers.get("Content-Length", 0))
        path = urlsplit(self.path).path.removeprefix("/api/public/v1")
        request = Request(
            self.command, path, dict(self.headers), self.rfile.read(length)
        )
        reply = fake.answer(request)
        if fake.stop_after_upload and path == "/upload":
            self.server.stop()
        if isinstance(reply, str):
            if reply == HANG:
                time.sleep(2)
            self.close_connection = True
            return
        body = reply.body
        if not isinstance(body, bytes):
            body = json.dumps(body).encode()
        self.send_response(reply.status)
        if reply.location:
            self.send_header("Location", reply.location)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: Any) -> None:
        pass


class _Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, fake: FakePostiz) -> None:
        super().__init__(("127.0.0.1", 0), _Handler)
        self.fake = fake
        self._stopping = threading.Lock()
        self._stopped = False

    def stop(self) -> None:
        with self._stopping:
            if not self._stopped:
                self._stopped = True
                self.shutdown()
                self.server_close()


@contextmanager
def listening() -> Iterator[FakePostiz]:
    """A running fake for a process that has no network guard."""
    fake = FakePostiz()
    server = _Server(fake)
    fake.url = f"http://127.0.0.1:{server.server_address[1]}"
    # shutdown() waits for the next poll, and every test stops a server.
    thread = threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True)
    thread.start()
    try:
        yield fake
    finally:
        server.stop()


@contextmanager
def serving(monkeypatch: pytest.MonkeyPatch) -> Iterator[FakePostiz]:
    """A running fake, the one address the test may also reach."""
    with listening() as fake:
        host, port = "127.0.0.1", urlsplit(fake.url).port
        refuse_connect = socket.socket.connect
        refuse_lookup = socket.getaddrinfo

        def connect(sock: socket.socket, address: Any) -> None:
            allowed = address == (host, port)
            (_CONNECT if allowed else refuse_connect)(sock, address)

        def lookup(name: Any, service: Any, *args: Any, **kwargs: Any) -> Any:
            allowed = (name, service) == (host, port)
            resolve = _GETADDRINFO if allowed else refuse_lookup
            return resolve(name, service, *args, **kwargs)

        monkeypatch.setattr(socket.socket, "connect", connect)
        monkeypatch.setattr(socket, "getaddrinfo", lookup)
        yield fake

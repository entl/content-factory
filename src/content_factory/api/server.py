"""Serves the application on a loopback socket of its own."""

import socket
import sys

import uvicorn

from content_factory.api.app import Api
from content_factory.errors import ServeError

# Never anything but loopback: there is no sign-in and no HTTPS.
HOST = "127.0.0.1"
# How long a slow download may delay the stop.
_STOP_SECONDS = 3


def bind(port: int) -> socket.socket:
    """A socket no other program can share the port of."""
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        if sys.platform == "win32":
            # SO_REUSEADDR on Windows would let a second program take the port.
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:
            # Lets a restart bind while old connections are still closing.
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        listener.bind((HOST, port))
        # Already here, so that a request made once the address is printed waits.
        listener.listen()
    except OSError as error:
        listener.close()
        raise ServeError(f"cannot use port {port}: {error.strerror}") from None
    return listener


class _Server(uvicorn.Server):
    def __init__(self, config: uvicorn.Config, api: Api) -> None:
        super().__init__(config)
        self._api = api

    async def shutdown(self, sockets: list[socket.socket] | None = None) -> None:
        # An event stream never ends by itself, and the server waits for it.
        self._api.changes.close()
        await super().shutdown(sockets)


def serve(api: Api, listener: socket.socket) -> None:
    """Until Ctrl+C, which is raised again as `KeyboardInterrupt` afterwards."""
    config = uvicorn.Config(
        api.app,
        proxy_headers=False,
        ws="none",
        lifespan="off",
        access_log=False,
        log_config=None,
        log_level="warning",
        timeout_graceful_shutdown=_STOP_SECONDS,
    )
    _Server(config, api).run(sockets=[listener])

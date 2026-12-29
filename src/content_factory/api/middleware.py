"""What stands in front of every route, as plain ASGI."""

from starlette.datastructures import MutableHeaders
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from content_factory.api.access import OwnerOnlyWrites, OwnOrigin

_REASONS = {401: "the owner secret is needed", 403: "refused"}


class AccessControl:
    """Refuses before any route runs and before a body is read."""

    def __init__(self, app: ASGIApp, origin: OwnOrigin, writes: OwnerOnlyWrites):
        self._app = app
        self._origin = origin
        self._writes = writes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "lifespan":
            await self._app(scope, receive, send)
            return
        if scope["type"] != "http":  # no WebSockets
            await send({"type": "websocket.close"})
            return
        headers = scope["headers"]
        status = self._origin.refusal(headers) or self._writes.refusal(
            scope["method"], headers
        )
        if status is None:
            await self._app(scope, receive, send)
            return
        challenge = {"WWW-Authenticate": "Bearer"} if status == 401 else None
        response = JSONResponse({"detail": _REASONS[status]}, status, challenge)
        await response(scope, receive, send)


class NoSniff:
    """Tells browsers to take every response for what it says it is.

    It is outermost, so that refusals and server errors carry it too.
    """

    def __init__(self, app: ASGIApp) -> None:
        self._app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        async def send_marked(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers["X-Content-Type-Options"] = "nosniff"
            await send(message)

        await self._app(scope, receive, send_marked)

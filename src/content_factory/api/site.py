"""Puts the web UI beside the API, on the same address."""

from starlette.responses import FileResponse, JSONResponse, Response
from starlette.types import ASGIApp, Receive, Scope, Send

from content_factory.api.web_build import WebBuild

# The app loads nothing from elsewhere, and no page may frame it.
_POLICY = (
    "default-src 'self'; object-src 'none'; base-uri 'none'; "
    "form-action 'self'; frame-ancestors 'none'"
)


class WebSite:
    """`/api` goes to the API; every other path is the web UI's."""

    def __init__(self, api: ASGIApp, build: WebBuild) -> None:
        self._api = api
        self._build = build

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or _is_api(scope["path"]):
            await self._api(scope, receive, send)
            return
        response = self._answer(scope["method"], scope["path"])
        response.headers["Content-Security-Policy"] = _POLICY
        await response(scope, receive, send)

    def _answer(self, method: str, path: str) -> Response:
        if method not in ("GET", "HEAD"):
            return JSONResponse(
                {"detail": "Method Not Allowed"}, 405, {"Allow": "GET, HEAD"}
            )
        found = self._build.find(path)
        if found is None:
            return JSONResponse({"detail": "not found"}, 404)
        headers = {"Cache-Control": "no-cache"} if found.is_page else None
        return FileResponse(found.path, media_type=found.content_type, headers=headers)


def _is_api(path: str) -> bool:
    return path == "/api" or path.startswith("/api/")

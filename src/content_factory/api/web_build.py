"""The files of the built web UI."""

from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from content_factory.api.plain_paths import is_plain

_PAGE = "index.html"
# Named here because `mimetypes` reads the Windows registry, which may call a
# script plain text; with `nosniff` a browser then runs nothing.
_CONTENT_TYPES = {
    ".css": "text/css",
    ".html": "text/html",
    ".ico": "image/x-icon",
    ".js": "text/javascript",
    ".json": "application/json",
    ".png": "image/png",
    ".svg": "image/svg+xml",
    ".woff2": "font/woff2",
}
_UNKNOWN_TYPE = "application/octet-stream"


@dataclass(frozen=True)
class WebFile:
    path: Path
    content_type: str
    is_page: bool  # the one file whose name stays when the app is built again


class WebBuild:
    """Looks at the folder on every request, so that a new build is picked up."""

    def __init__(self, folder: Path) -> None:
        self._folder = folder

    def is_built(self) -> bool:
        return self._file(_PAGE) is not None

    def find(self, path: str) -> WebFile | None:
        """What answers the path of a request, or None when nothing does.

        A path without a file extension is one of the app's pages, which the
        app itself tells apart.
        """
        relative = path.removeprefix("/").removesuffix("/")
        if not relative:
            return self._file(_PAGE)
        if not is_plain(relative):
            return None
        found = self._file(relative)
        if found is None and not PurePosixPath(relative).suffix:
            return self._file(_PAGE)
        return found

    def _file(self, relative: str) -> WebFile | None:
        """The file in the folder, unless a link leads it out of there."""
        try:
            root = self._folder.resolve()
            file = (root / relative).resolve()
            if not file.is_relative_to(root) or not file.is_file():
                return None
        except (OSError, RuntimeError):  # RuntimeError: a symlink loop
            return None
        content_type = _CONTENT_TYPES.get(file.suffix.lower(), _UNKNOWN_TYPE)
        return WebFile(file, content_type, is_page=file == root / _PAGE)

"""Differs after files are written, without reading them."""

from pathlib import Path


class FileStamps:
    def __init__(self, *paths: Path) -> None:
        self._paths = paths

    def __call__(self) -> str:
        return " ".join(_stamp(path) for path in self._paths)


def _stamp(path: Path) -> str:
    try:
        status = path.stat()
    except FileNotFoundError:
        return "missing"
    except OSError:  # the other files and the database are still watched
        return "unknown"
    return f"{status.st_size}:{status.st_mtime_ns}"

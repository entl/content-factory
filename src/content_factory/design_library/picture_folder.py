"""The picture files in `DATA_DIR/design-pictures`."""

import contextlib
import errno
from pathlib import Path

from content_factory.files import Obstructed, check_destination, write_atomically
from content_factory.storage.records import PictureKind

FOLDER = "design-pictures"
_SUBFOLDERS: dict[PictureKind, str] = {"still": "stills", "reference": "references"}
# The types a browser shows without running anything in them.
_SHOWN = frozenset({".png", ".jpg", ".jpeg", ".webp"})


class DiskPictureFiles:
    def __init__(self, data_dir: Path) -> None:
        self._data_dir = data_dir

    def path(self, design_id: str, kind: PictureKind, file_name: str) -> Path:
        return self._data_dir / FOLDER / design_id / _SUBFOLDERS[kind] / file_name

    def can_show(self, design_id: str, kind: PictureKind, file_name: str) -> bool:
        if not _is_plain_name(file_name):
            return False
        path = self.path(design_id, kind, file_name)
        if path.suffix.lower() not in _SHOWN:
            return False
        try:
            check_destination(self._data_dir, path)  # no link on the way
        except Obstructed:
            return False
        return path.is_file()

    def delete(self, design_id: str, kind: PictureKind, file_name: str) -> None:
        """Best effort: a file that stays is shown by nothing."""
        if self.can_show(design_id, kind, file_name):
            with contextlib.suppress(OSError):
                self.path(design_id, kind, file_name).unlink()

    def write(
        self, design_id: str, kind: PictureKind, file_name: str, content: bytes
    ) -> None:
        """Creates missing folders. Raises `OSError` rather than follow a link."""
        path = self.path(design_id, kind, file_name)
        try:
            check_destination(self._data_dir, path)
        except Obstructed as error:
            # A failed file operation to the callers, which try it again later.
            raise OSError(errno.EEXIST, str(error)) from None
        write_atomically(path, content)


def _is_plain_name(name: str) -> bool:
    """A name of a file in the folder itself; a colon names a stream on Windows."""
    return name not in ("", ".", "..") and not any(each in name for each in "/\\:\0")

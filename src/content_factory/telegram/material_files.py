"""The files of a decision's material. Nothing outside DATA_DIR is read."""

import os
from dataclasses import dataclass
from pathlib import Path

from content_factory.errors import MaterialError
from content_factory.material import path_in_data_dir

# Telegram bots upload less than 50 MB.
SIZE_LIMIT = 50_000_000
ENTRY_LIMIT = 5_000


class NotSendable(Exception):
    """A file that will not be sent; the message says why."""


class UploadFailed(NotSendable):
    """A file that was tried and did not arrive."""

    def __init__(self) -> None:
        super().__init__("upload failed")


@dataclass(frozen=True)
class Listing:
    files: tuple[str, ...]  # paths inside DATA_DIR, in the order to send them
    is_folder: bool
    left_something_out: bool = False


class MaterialFiles:
    def __init__(self, data_dir: Path) -> None:
        self._data_dir = data_dir

    def list_material(self, material: str) -> Listing:
        path = self._checked(material)
        try:
            if path.is_file():
                return Listing((material,), is_folder=False)
            if path.is_dir():
                return self._list_folder(material)
            raise NotSendable("unsupported" if path.exists() else "missing")
        except OSError:  # access denied or a name too long, for example
            raise NotSendable("could not be read") from None

    def read(self, relative: str) -> bytes:
        path = self._checked(relative)
        try:
            if not path.is_file():
                raise NotSendable("missing")
            with path.open("rb") as file:
                if os.fstat(file.fileno()).st_size >= SIZE_LIMIT:
                    raise NotSendable("50 MB or more")
                # Bounded, in case the file grows while it is read.
                content = file.read(SIZE_LIMIT)
        except FileNotFoundError:
            raise NotSendable("missing") from None
        except OSError:
            raise NotSendable("could not be read") from None
        if len(content) >= SIZE_LIMIT:
            raise NotSendable("50 MB or more")
        return content

    def _checked(self, relative: str) -> Path:
        """The resolved path, verified now: a link may have changed it."""
        try:
            resolved = path_in_data_dir(relative, self._data_dir)
        except MaterialError:
            raise NotSendable("outside DATA_DIR") from None
        return self._data_dir.resolve() / resolved

    def _list_folder(self, folder: str) -> Listing:
        """Files nearest to the top first, then by name. Links are not followed."""
        files: list[str] = []
        level = [folder]
        looked_at = 0
        left_out = False
        while level:
            found: list[tuple[str, str]] = []
            below: list[tuple[str, str]] = []
            for prefix in level:
                try:
                    with os.scandir(self._checked(prefix)) as entries:
                        for entry in entries:
                            if looked_at == ENTRY_LIMIT:
                                left_out = True
                                break
                            looked_at += 1
                            if entry.name.startswith("."):
                                continue
                            path = (entry.name, f"{prefix}/{entry.name}")
                            if entry.name == "node_modules" or (
                                entry.is_symlink() or entry.is_junction()
                            ):
                                left_out = True
                            elif entry.is_dir():
                                below.append(path)
                            elif entry.is_file():
                                found.append(path)
                except (OSError, NotSendable):
                    left_out = True
            files += [path for _, path in sorted(found)]
            level = [path for _, path in sorted(below)]
        return Listing(tuple(files), is_folder=True, left_something_out=left_out)

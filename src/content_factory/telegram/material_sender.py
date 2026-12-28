"""Sends a decision's material, each type in its own way."""

import threading
from collections.abc import Callable
from pathlib import PurePosixPath

from content_factory.telegram.client import Broken, FileKind, Rejected, Stopped
from content_factory.telegram.items import Item
from content_factory.telegram.limits import CAPTION_UNITS, shorten, split_under
from content_factory.telegram.material_files import (
    MaterialFiles,
    NotSendable,
    UploadFailed,
)
from content_factory.telegram.owner_chat import OwnerChat
from content_factory.telegram.texts import NotSent, Unsent

_TYPES = {
    ".md": "text",
    ".txt": "text",
    ".jpg": "image",
    ".jpeg": "image",
    ".png": "image",
    ".webp": "image",
    ".mp4": "video",
}
# The most of each type that is sent from a folder.
_FOLDER_PLACES = {"text": 2, "image": 6, "video": 1}
_PHOTO_LIMIT = 10_000_000
_TEXT_MESSAGES = 3
_UPLOAD_TRIES = 3


class MaterialSender:
    def __init__(
        self, files: MaterialFiles, chat: OwnerChat, stop: threading.Event
    ) -> None:
        self._files = files
        self._chat = chat
        self._stop = stop
        self._senders: dict[str, Callable[[Item, str, bytes], None]] = {
            "text": self._send_text,
            "image": self._send_image,
            "video": self._send_video,
        }

    def send(self, item: Item, material: str) -> NotSent:
        try:
            listing = self._files.list_material(material)
        except NotSendable as reason:
            return NotSent((Unsent(material, str(reason)),))
        if not listing.files:
            return NotSent(
                (Unsent(material, "nothing to show"),),
                material if listing.left_something_out else None,
            )
        places = dict(_FOLDER_PLACES)
        unsent: list[Unsent] = []
        left_out = listing.left_something_out
        for path in listing.files:
            kind = _TYPES.get(PurePosixPath(path).suffix.lower())
            if kind is None:
                unsent.append(Unsent(path, "unsupported"))
                continue
            if places[kind] == 0:
                left_out = True
                continue
            try:
                self._senders[kind](item, path, self._files.read(path))
            except UploadFailed as reason:
                unsent.append(Unsent(path, str(reason)))
            except NotSendable as reason:
                unsent.append(Unsent(path, str(reason)))
                continue  # only a file that was tried takes up a place
            places[kind] -= 1
        incomplete = listing.is_folder and (left_out or bool(unsent))
        return NotSent(tuple(unsent), material if incomplete else None)

    def _send_text(self, item: Item, path: str, content: bytes) -> None:
        try:
            text = content.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise NotSendable("unsupported") from None
        messages = split_under(f"{shorten(path, CAPTION_UNITS)}\n\n", text)
        if len(messages) > _TEXT_MESSAGES:
            self._upload(item, "document", path, content)
            return
        for message in messages:
            self._chat.send(item, message)

    def _send_image(self, item: Item, path: str, content: bytes) -> None:
        if len(content) <= _PHOTO_LIMIT:
            try:
                self._try_upload(item, "photo", path, content)
                return
            except Rejected as error:
                if error.status == 403:
                    raise
        self._upload(item, "document", path, content)

    def _send_video(self, item: Item, path: str, content: bytes) -> None:
        self._upload(item, "video", path, content)

    def _upload(self, item: Item, kind: FileKind, path: str, content: bytes) -> None:
        try:
            self._try_upload(item, kind, path, content)
        except Rejected as error:
            # 403 is about the chat. Anything else is taken to be about this
            # file; if the chat is at fault, the next message is refused too.
            if error.status == 403:
                raise
            raise UploadFailed from None

    def _try_upload(
        self, item: Item, kind: FileKind, path: str, content: bytes
    ) -> None:
        name = PurePosixPath(path).name
        caption = shorten(path, CAPTION_UNITS)
        for attempt in range(1, _UPLOAD_TRIES + 1):
            try:
                self._chat.send_file(item, kind, name, content, caption)
                return
            except Broken:
                if attempt < _UPLOAD_TRIES and self._stop.wait(attempt):
                    raise Stopped from None
        raise UploadFailed

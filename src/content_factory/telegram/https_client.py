"""The Telegram Bot API over the standard library's HTTPS connection.

The token is part of every request path, so nothing from a request or a
response is ever put into an error.
"""

import json
import re
import ssl
import uuid
from http.client import HTTPSConnection
from typing import Any

from content_factory.errors import TelegramBotError
from content_factory.settings import Secret
from content_factory.telegram.client import (
    AskForReply,
    Broken,
    Conflict,
    FileKind,
    Markup,
    Rejected,
    TelegramError,
    TokenRefused,
    TooManyRequests,
    Unreachable,
)

HOST = "api.telegram.org"
POLL_SECONDS = 10
# Short enough that the bot stops soon when a connection hangs.
REQUEST_SECONDS = 15
UPLOAD_SECONDS = 120
_UPLOADS: dict[FileKind, str] = {
    "photo": "sendPhoto",
    "video": "sendVideo",
    "document": "sendDocument",
}
_NO_PREVIEW = {"is_disabled": True}


def _markup(markup: Markup) -> dict[str, object]:
    if isinstance(markup, AskForReply):
        return {"force_reply": True}
    return {
        "inline_keyboard": [
            [{"text": each.label, "callback_data": each.data} for each in row]
            for row in markup.rows
        ]
    }


def _retry_after(response: object) -> int:
    try:
        seconds = response["parameters"]["retry_after"]  # type: ignore[index]
    except (KeyError, TypeError):
        return 1
    return max(seconds, 1) if isinstance(seconds, int) else 1


def _multipart(
    fields: dict[str, str], file_field: str, name: str, content: bytes
) -> tuple[bytes, str]:
    """The body and its content type."""
    boundary = uuid.uuid4().hex
    safe_name = name.replace('"', "_").replace("\r", "_").replace("\n", "_")
    parts = [
        f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n'
        f"{value}\r\n".encode()
        for key, value in fields.items()
    ]
    parts.append(
        f'--{boundary}\r\nContent-Disposition: form-data; name="{file_field}"; '
        f'filename="{safe_name}"\r\n'
        "Content-Type: application/octet-stream\r\n\r\n".encode(
            errors="backslashreplace"
        )
    )
    parts += [content, f"\r\n--{boundary}--\r\n".encode()]
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


class HttpsTelegramClient:
    def __init__(self, token: Secret) -> None:
        # Checked here because the token becomes part of every request path.
        if not re.fullmatch(r"[0-9]+:[A-Za-z0-9_-]+", token.get_secret_value()):
            raise TelegramBotError(
                "TELEGRAM_BOT_TOKEN must be <digits>:<letters, digits, _ or ->"
            )
        self._token = token

    @property
    def bot_id(self) -> str:
        return self._token.get_secret_value().partition(":")[0]

    def get_me(self) -> None:
        """Ask who the bot is, which changes nothing and shows the token works."""
        self._call("getMe", {})

    def get_updates(self, offset: int | None) -> list[object]:
        params: dict[str, object] = {
            "timeout": POLL_SECONDS,
            "allowed_updates": ["message", "callback_query"],
        }
        if offset is not None:
            params["offset"] = offset
        updates = self._call("getUpdates", params)
        if not isinstance(updates, list):
            raise Broken("getUpdates", "an unreadable response")
        return updates

    def send_message(
        self, chat_id: int, text: str, markup: Markup | None = None
    ) -> int:
        params: dict[str, object] = {
            "chat_id": chat_id,
            "text": text,
            "link_preview_options": _NO_PREVIEW,
        }
        if markup is not None:
            params["reply_markup"] = _markup(markup)
        return self._message_id("sendMessage", self._call("sendMessage", params))

    def send_file(
        self, chat_id: int, kind: FileKind, name: str, content: bytes, caption: str
    ) -> int:
        method = _UPLOADS[kind]
        fields = {"chat_id": str(chat_id), "caption": caption}
        if kind == "video":
            fields["supports_streaming"] = "true"
        body, content_type = _multipart(fields, kind, name, content)
        result = self._request(method, body, content_type, UPLOAD_SECONDS)
        return self._message_id(method, result)

    def edit_message(self, chat_id: int, message_id: int, text: str) -> None:
        # Without reply_markup, Telegram removes the buttons.
        self._call(
            "editMessageText",
            {
                "chat_id": chat_id,
                "message_id": message_id,
                "text": text,
                "link_preview_options": _NO_PREVIEW,
            },
        )

    def answer_tap(self, tap_id: str, text: str) -> None:
        self._call("answerCallbackQuery", {"callback_query_id": tap_id, "text": text})

    def _message_id(self, method: str, result: object) -> int:
        message_id = result.get("message_id") if isinstance(result, dict) else None
        if not isinstance(message_id, int):
            raise Broken(method, "an unreadable response")
        return message_id

    def _call(self, method: str, params: dict[str, object]) -> Any:
        return self._request(
            method, json.dumps(params).encode(), "application/json", REQUEST_SECONDS
        )

    def _request(
        self, method: str, body: bytes, content_type: str, seconds: int
    ) -> Any:
        status, response = self._exchange(method, body, content_type, seconds)
        if 200 <= status < 300:
            if isinstance(response, dict) and response.get("ok") is True:
                return response.get("result")
            raise Broken(method, "an unreadable response")
        raise self._failure(method, status, response)

    def _failure(self, method: str, status: int, response: object) -> TelegramError:
        if status in (401, 404):
            return TokenRefused(method, f"HTTP {status}")
        if status == 409:
            return Conflict(method, f"HTTP {status}")
        if status == 429:
            return TooManyRequests(method, _retry_after(response))
        if 400 <= status < 500:
            return Rejected(method, status)
        return Broken(method, f"HTTP {status}")

    def _exchange(
        self, method: str, body: bytes, content_type: str, seconds: int
    ) -> tuple[int, object]:
        """The status and the parsed body, or None when it is not JSON."""
        connection = HTTPSConnection(
            HOST, timeout=seconds, context=ssl.create_default_context()
        )
        try:
            try:
                connection.connect()
            except Exception as error:  # noqa: BLE001 - its message is not safe
                raise Unreachable(method, type(error).__name__) from None
            try:
                connection.request(
                    "POST",
                    f"/bot{self._token.get_secret_value()}/{method}",
                    body=body,
                    headers={"Content-Type": content_type},
                )
                response = connection.getresponse()
                status = response.status
                received = response.read()
            except Exception as error:  # noqa: BLE001 - its message is not safe
                raise Broken(method, type(error).__name__) from None
        finally:
            connection.close()
        try:
            return status, json.loads(received)
        except (ValueError, RecursionError):
            return status, None

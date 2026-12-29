"""A fake Telegram server that stands in for HTTPSConnection, and a test bot."""

import json
import re
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import timedelta
from functools import partial
from io import BytesIO
from pathlib import Path
from typing import Any

import psycopg

from content_factory.decisions import DecisionService
from content_factory.publish_confirmation import StorePublishConfirmation
from content_factory.settings import Secret
from content_factory.storage.postgres import open_store
from content_factory.storage.records import (
    Decision,
    NewDecision,
    NewEpisode,
    NewPublication,
    NewSerial,
    Publication,
)
from content_factory.telegram.bot import TelegramBot
from content_factory.telegram.https_client import HttpsTelegramClient

BOT_ID = "123456"
TOKEN = f"{BOT_ID}:DISTINCTIVE-fake_token"
OWNER = 4242
STRANGER = 999
URL = f"https://api.telegram.org/bot{TOKEN}/getUpdates"


@dataclass
class Failure:
    """How one request goes wrong, after the connection was made."""

    status: int | None = None
    retry_after: int | None = None
    error: BaseException | None = None  # raised while sending


def broken() -> Failure:
    return Failure(error=ConnectionResetError(URL))


@dataclass
class Sent:
    message_id: int
    method: str
    text: str = ""  # the text or the caption
    markup: dict[str, Any] | None = None
    file_name: str = ""
    content: bytes = b""

    @property
    def buttons(self) -> dict[str, str]:
        rows = (self.markup or {}).get("inline_keyboard", [])
        return {each["text"]: each["callback_data"] for row in rows for each in row}


def units(text: str) -> int:
    return len(text.encode("utf-16-le")) // 2


class FakeTelegram:
    def __init__(self) -> None:
        self.messages: dict[int, Sent] = {}
        self.requests: list[str] = []
        self.tap_answers: list[str] = []
        self.updates: list[dict[str, Any]] = []
        self.offsets: list[int | None] = []
        self.failures: dict[str, list[Failure]] = {}
        self.always: dict[str, Failure] = {}
        self.offline = False  # no connection can be made
        self.on_request: Callable[[str], None] = lambda method: None
        self._next_message = 100
        self._next_update = 1

    def __call__(self, host: str, **kwargs: Any) -> "Connection":
        assert host == "api.telegram.org"
        assert kwargs["timeout"] > 0
        assert kwargs["context"].check_hostname
        return Connection(self)

    # What the owner and others do.

    def tap(
        self,
        message: Sent | int,
        button: str,
        *,
        sender: int = OWNER,
        chat: int = OWNER,
        chat_type: str = "private",
    ) -> None:
        if isinstance(message, Sent):
            data, message_id = message.buttons[button], message.message_id
        else:
            data, message_id = button, message
        self.add_update(
            callback_query={
                "id": f"tap{self._next_update}",
                "from": {"id": sender},
                "message": {
                    "message_id": message_id,
                    "chat": {"id": chat, "type": chat_type},
                },
                "data": data,
            }
        )

    def write(
        self,
        text: str | None,
        reply_to: Sent | None = None,
        *,
        sender: int = OWNER,
        chat: int = OWNER,
        chat_type: str = "private",
    ) -> None:
        message: dict[str, Any] = {
            "message_id": 9000 + self._next_update,
            "from": {"id": sender},
            "chat": {"id": chat, "type": chat_type},
        }
        if text is not None:
            message["text"] = text
        if reply_to is not None:
            message["reply_to_message"] = {"message_id": reply_to.message_id}
        self.add_update(message=message)

    def add_update(self, **content: Any) -> None:
        self.updates.append({"update_id": self._next_update} | content)
        self._next_update += 1

    # What the owner sees.

    @property
    def sent(self) -> list[Sent]:
        return list(self.messages.values())

    @property
    def with_buttons(self) -> list[Sent]:
        return [each for each in self.sent if each.buttons]

    def texts(self) -> list[str]:
        return [each.text for each in self.sent]

    def files(self, method: str) -> list[str]:
        return [each.file_name for each in self.sent if each.method == method]

    # The server.

    def handle(self, method: str, params: dict[str, Any], upload: Sent) -> Any:
        if method == "getUpdates":
            assert params["timeout"] > 0
            assert params["allowed_updates"] == ["message", "callback_query"]
            offset = params.get("offset")
            self.offsets.append(offset)
            if offset is not None:
                self.updates = [u for u in self.updates if u["update_id"] >= offset]
            return list(self.updates)
        if method == "getMe":
            return {"id": int(BOT_ID), "is_bot": True}
        if method == "answerCallbackQuery":
            self.tap_answers.append(params["text"])
            return True
        if method == "editMessageText":
            assert units(params["text"]) <= 4096
            message = self.messages[params["message_id"]]
            message.text, message.markup = params["text"], params.get("reply_markup")
            return True
        if method == "sendMessage":
            assert "parse_mode" not in params
            assert params["link_preview_options"] == {"is_disabled": True}
            assert params["text"].strip()
            assert units(params["text"]) <= 4096
            upload.text = params["text"]
            upload.markup = params.get("reply_markup")
        else:
            assert units(upload.text) <= 1024
        assert int(params["chat_id"]) == OWNER
        self.messages[upload.message_id] = upload
        return {"message_id": upload.message_id}

    def message_for(self, method: str) -> Sent:
        self._next_message += 1
        return Sent(self._next_message, method)


class Connection:
    def __init__(self, fake: FakeTelegram) -> None:
        self._fake = fake
        self._connected = False
        self._failure: Failure | None = None
        self._response = BytesIO()
        self.status = 200

    def connect(self) -> None:
        if self._fake.offline:
            raise ConnectionRefusedError(URL)
        self._connected = True

    def request(
        self, method: str, path: str, body: bytes, headers: dict[str, str]
    ) -> None:
        assert self._connected, "connect() must come first"
        assert method == "POST"
        prefix = f"/bot{TOKEN}/"
        assert path.startswith(prefix)
        name = path.removeprefix(prefix)
        fake = self._fake
        fake.requests.append(name)
        fake.on_request(name)
        queued = fake.failures.get(name)
        failure = queued.pop(0) if queued else fake.always.get(name)
        if failure is not None:
            self._fail(failure)
            return
        upload = fake.message_for(name)
        content_type = headers["Content-Type"]
        if content_type == "application/json":
            params = json.loads(body)
        else:
            params = _multipart(body, content_type, upload)
        self._reply(200, {"ok": True, "result": fake.handle(name, params, upload)})

    def _fail(self, failure: Failure) -> None:
        if failure.error is not None:
            raise failure.error
        assert failure.status is not None
        body: dict[str, Any] = {"ok": False, "description": f"SECRET-WORDS {URL}"}
        if failure.retry_after is not None:
            body["parameters"] = {"retry_after": failure.retry_after}
        self._reply(failure.status, body)

    def _reply(self, status: int, body: dict[str, Any]) -> None:
        self.status = status
        self._response = BytesIO(json.dumps(body).encode())

    def getresponse(self) -> "Connection":
        return self

    def read(self) -> bytes:
        return self._response.read()

    def close(self) -> None:
        pass


def _multipart(body: bytes, content_type: str, upload: Sent) -> dict[str, str]:
    boundary = content_type.split("boundary=")[1].encode()
    params = {}
    for part in body.split(b"--" + boundary)[1:-1]:
        head, _, value = part[2:-2].partition(b"\r\n\r\n")
        name = re.search(rb' name="([^"]*)"', head)
        assert name is not None
        file_name = re.search(rb' filename="([^"]*)"', head)
        if file_name is None:
            params[name[1].decode()] = value.decode()
        else:
            upload.file_name = file_name[1].decode()
            upload.content = value
    upload.text = params.get("caption", "")
    return params


class Stop(threading.Event):
    """A stop event whose waits take no time and are remembered."""

    def __init__(self) -> None:
        super().__init__()
        self.waits: list[float] = []
        self.on_wait: Callable[[], None] = lambda: None

    def wait(self, timeout: float | None = None) -> bool:
        assert timeout is not None
        self.waits.append(timeout)
        if len(self.waits) > 50:
            raise AssertionError("the bot keeps waiting")
        self.on_wait()
        return self.is_set()


@dataclass
class Clock:
    now: float = 1000.0

    def __call__(self) -> float:
        return self.now


@dataclass
class World:
    """The database, the data folder and the fake server a bot works with."""

    database: Secret
    data_dir: Path
    server: FakeTelegram
    clock: Clock = field(default_factory=Clock)

    def bot(self) -> TelegramBot:
        """A new instance, as after a restart."""
        opener = partial(open_store, self.database)
        return TelegramBot(
            HttpsTelegramClient(Secret(TOKEN)),
            opener,
            DecisionService(opener, self.data_dir, []),
            StorePublishConfirmation(opener),
            self.data_dir,
            OWNER,
            clock=self.clock,
        )

    def run(
        self,
        bot: TelegramBot | None = None,
        rounds: int = 1,
        stop: Stop | None = None,
    ) -> Stop:
        """Run `rounds` rounds, then send what they made due and stop.

        A round whose `getUpdates` fails counts too.
        """
        stop = stop or Stop()
        polls = 0

        def count(method: str) -> None:
            nonlocal polls
            if method == "getUpdates":
                polls += 1
                if polls > rounds:
                    stop.set()

        self.server.on_request = count
        (bot or self.bot()).run(stop)
        return stop

    def open(
        self,
        reason: str = "ready to judge",
        material: str | None = None,
        **fields: Any,
    ) -> Decision:
        """Insert a decision without the bot being told."""
        fields = {"kind": "approval", "subject": "vision"} | fields
        with open_store(self.database) as store:
            return store.decisions.open(
                NewDecision(reason=reason, material=material, **fields)
            )

    def decision(self, decision_id: int) -> Decision:
        with open_store(self.database) as store:
            found = store.decisions.get(decision_id)
        assert found is not None
        return found

    def draft(self) -> Publication:
        with open_store(self.database) as store:
            serial = store.serials.add(NewSerial(slug="fox", status="production"))
            episode = store.episodes.add(
                NewEpisode(serial_id=serial.id, number=2, status="draft_sent")
            )
            return store.publications.record_draft(
                NewPublication(episode_id=episode.id, platform="tiktok")
            )

    def sql(self, statement: str) -> None:
        url = self.database.get_secret_value()
        with psycopg.connect(url, autocommit=True) as connection:
            connection.execute(statement.encode())

    def age_messages(self, age: timedelta) -> None:
        self.sql(
            "UPDATE telegram_messages "
            f"SET sent_at = now() - interval '{age.total_seconds()} seconds'"
        )

    def write_file(self, relative: str, content: bytes = b"x") -> Path:
        path = self.data_dir / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        return path

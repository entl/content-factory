"""What `serve` checks before it starts the worker and the bot.

No message holds a setting's value: each is made here, or by code whose errors
are known to hold none.
"""

import threading
from collections.abc import Callable
from concurrent.futures import Future
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import Any

from content_factory import elevenlabs, ffmpeg
from content_factory.agent_run import sign_in_problem
from content_factory.errors import StartupRefused, StorageError, TelegramBotError
from content_factory.files import UnusableText, read_text, write_temporary
from content_factory.pipeline.casting import UnusableVoiceList
from content_factory.pipeline.voice_list import SerialCasting
from content_factory.postiz.client import PostizError
from content_factory.postiz.http_client import HttpPostizClient
from content_factory.postiz.publisher import only_tiktok_channel
from content_factory.production.episode import policy_file
from content_factory.production.ports import StepFailed
from content_factory.settings import (
    API_OWNER_SECRET,
    BACKUP_DIR,
    DATA_DIR,
    DATABASE_URL,
    DESIGN_MAX_ROUNDS,
    ELEVENLABS_API_KEY,
    ELEVENLABS_MONTHLY_CREDITS,
    MAX_PROPOSED_DESIGNS,
    MAX_UNPUBLISHED_DRAFTS,
    MAX_WAITING_RESEARCHER_IDEAS,
    POSTIZ_API_KEY,
    POSTIZ_URL,
    PUBLISH_HOUR,
    SFX_MAX_CREDITS_PER_EPISODE,
    TELEGRAM_BOT_TOKEN,
    TELEGRAM_OWNER_ID,
    TREND_ANALYSIS,
    TREND_ANALYSIS_MAX_TURNS,
    VOICE_MAX_CREDITS_PER_TAKE,
    InvalidSetting,
    Secret,
    SettingsError,
    Variable,
    is_set,
    load_settings,
)
from content_factory.storage.postgres import open_saver, open_store
from content_factory.telegram.client import TelegramError, TokenRefused
from content_factory.telegram.https_client import HttpsTelegramClient

# How long any one service or program may take to answer.
CHECK_SECONDS = 30.0

_NEEDED: tuple[Variable[Any], ...] = (
    DATA_DIR,
    DATABASE_URL,
    ELEVENLABS_API_KEY,
    ELEVENLABS_MONTHLY_CREDITS,
    VOICE_MAX_CREDITS_PER_TAKE,
    SFX_MAX_CREDITS_PER_EPISODE,
    TELEGRAM_BOT_TOKEN,
    TELEGRAM_OWNER_ID,
    POSTIZ_URL,
    POSTIZ_API_KEY,
    # Optional, with a default, but the worker stops on an invalid one.
    PUBLISH_HOUR,
    MAX_UNPUBLISHED_DRAFTS,
    TREND_ANALYSIS,
    TREND_ANALYSIS_MAX_TURNS,
    MAX_WAITING_RESEARCHER_IDEAS,
    MAX_PROPOSED_DESIGNS,
    DESIGN_MAX_ROUNDS,
)


@dataclass(frozen=True)
class CreditLimits:
    monthly: int
    per_take: int
    per_episode: int

    def by_setting(self) -> dict[str, str]:
        """By setting name, as a child process's environment takes them."""
        return {
            ELEVENLABS_MONTHLY_CREDITS.name: str(self.monthly),
            VOICE_MAX_CREDITS_PER_TAKE.name: str(self.per_take),
            SFX_MAX_CREDITS_PER_EPISODE.name: str(self.per_episode),
        }


@dataclass(frozen=True)
class CheckedSettings:
    """What `serve` itself uses of the settings that passed the check."""

    data_dir: Path
    database_url: Secret
    owner_secret: Secret | None
    limits: CreditLimits


class _Problem(Exception):
    """One line naming the setting or service and what to do."""


class _Findings:
    def __init__(self) -> None:
        self.problems: list[str] = []

    def passes(self, check: Callable[[], object]) -> bool:
        try:
            check()
        except _Problem as problem:
            # One line each, whatever a file name or a service holds.
            line = " ".join(str(problem).split())
            if line not in self.problems:
                self.problems.append(line)
            return False
        return True


def check_startup() -> CheckedSettings:
    """Check all that the line needs; raises `StartupRefused` naming every lack.

    A check that depends on something already reported is skipped.
    """
    findings = _Findings()
    values: dict[str, Any] = {}

    def read(variable: Variable[Any]) -> None:
        try:
            values[variable.name] = load_settings(variable)[variable]
        except InvalidSetting as error:
            raise _Problem(f"{error}: correct it in .env") from None
        except SettingsError as error:
            raise _Problem(str(error)) from None

    for variable in _NEEDED:
        findings.passes(partial(read, variable))
    for optional in (API_OWNER_SECRET, BACKUP_DIR):
        if is_set(optional):
            findings.passes(partial(read, optional))

    def given(*variables: Variable[Any]) -> bool:
        return all(variable.name in values for variable in variables)

    if given(ELEVENLABS_API_KEY):
        key = values[ELEVENLABS_API_KEY.name]
        findings.passes(lambda: _elevenlabs_key(key))
    if given(DATA_DIR):
        data_dir = values[DATA_DIR.name]
        if findings.passes(lambda: _data_folder(data_dir)):
            findings.passes(lambda: _content_policy(data_dir))
            findings.passes(lambda: _voice_list(data_dir))
    if given(DATABASE_URL):
        address = values[DATABASE_URL.name]
        findings.passes(lambda: _within("the database", lambda: _database(address)))
    findings.passes(_claude_code)
    findings.passes(_media_tools)
    if given(TELEGRAM_BOT_TOKEN):
        token = values[TELEGRAM_BOT_TOKEN.name]
        findings.passes(lambda: _within("Telegram", lambda: _telegram(token)))
    if given(POSTIZ_URL, POSTIZ_API_KEY):
        url, api_key = values[POSTIZ_URL.name], values[POSTIZ_API_KEY.name]
        findings.passes(lambda: _within("Postiz", lambda: _postiz(url, api_key)))

    if findings.problems:
        raise StartupRefused(findings.problems)
    return CheckedSettings(
        data_dir=values[DATA_DIR.name],
        database_url=values[DATABASE_URL.name],
        owner_secret=values.get(API_OWNER_SECRET.name),
        limits=CreditLimits(
            values[ELEVENLABS_MONTHLY_CREDITS.name],
            values[VOICE_MAX_CREDITS_PER_TAKE.name],
            values[SFX_MAX_CREDITS_PER_EPISODE.name],
        ),
    )


def _within(service: str, check: Callable[[], None]) -> None:
    """Give up on a check that has not ended within `CHECK_SECONDS`.

    The clients' own time limits apply to each step of a connection only.
    """
    result: Future[None] = Future()

    def attempt() -> None:
        try:
            check()
        except BaseException as error:  # noqa: BLE001 - raised again by result()
            result.set_exception(error)
        else:
            result.set_result(None)

    threading.Thread(target=attempt, daemon=True).start()
    try:
        result.result(timeout=CHECK_SECONDS)
    except TimeoutError:
        raise _Problem(
            f"{service} did not answer within {CHECK_SECONDS:g} seconds: "
            "see that it is running"
        ) from None


def _elevenlabs_key(key: Secret) -> None:
    # Its form only: nothing free asks ElevenLabs whether it works.
    if not elevenlabs.is_api_key(key.get_secret_value()):
        raise _Problem(
            f"{ELEVENLABS_API_KEY.name} must be printable ASCII characters "
            "without spaces: copy the key again"
        )


def _data_folder(data_dir: Path) -> None:
    if not data_dir.is_dir():
        raise _Problem(
            f"{DATA_DIR.name}: the data folder does not exist: "
            "run `uv run content-factory init`"
        )
    try:
        # One file, one attempt: on Windows `tempfile` takes a refusal for a
        # name that is taken, and tries again for hours.
        write_temporary(data_dir / "startup-check", b"").unlink()
    except OSError:
        raise _Problem(
            f"{DATA_DIR.name}: the data folder cannot be written to: "
            "change its permissions"
        ) from None


def _content_policy(data_dir: Path) -> None:
    try:
        read_text(policy_file(data_dir))
    except UnusableText as error:
        raise _Problem(
            f"content policy: DATA_DIR/policy/content.md {error}: write it"
        ) from None


def _voice_list(data_dir: Path) -> None:
    try:
        SerialCasting(data_dir).voice_list()
    except UnusableVoiceList as error:
        # The message names the file, and so the data folder.
        message = str(error).replace(str(data_dir), DATA_DIR.name)
        raise _Problem(f"voice list: {message}") from None


def _database(address: Secret) -> None:
    try:
        with open_store(address):
            pass
        with open_saver(address):
            pass
    except StorageError as error:
        raise _Problem(
            f"{DATABASE_URL.name}: {error}: start the database with "
            "`docker compose up -d --wait` and run `uv run content-factory migrate`"
        ) from None


def _claude_code() -> None:
    problem = sign_in_problem(CHECK_SECONDS)
    if problem is not None:
        raise _Problem(f"Claude Code: {problem}")


def _media_tools() -> None:
    try:
        ffmpeg.find_tools()
    except ffmpeg.ToolMissingError as error:
        raise _Problem(f"{error}: install ffmpeg, with ffprobe (AGENTS.md)") from None


def _telegram(token: Secret) -> None:
    try:
        HttpsTelegramClient(token).get_me()
    except TelegramBotError as error:
        raise _Problem(str(error)) from None
    except TokenRefused as error:
        raise _Problem(
            f"Telegram: {error}: it refused {TELEGRAM_BOT_TOKEN.name}; get the "
            "token from BotFather"
        ) from None
    except TelegramError as error:
        raise _Problem(
            f"Telegram: {error}: it cannot be reached; check the network"
        ) from None


def _postiz(url: str, api_key: Secret) -> None:
    try:
        client = HttpPostizClient(url, api_key)
        only_tiktok_channel(client.channels())
    except ValueError as error:
        raise _Problem(str(error)) from None
    except PostizError as error:
        raise _Problem(
            f"{error}: start Postiz and check {POSTIZ_URL.name} and "
            f"{POSTIZ_API_KEY.name}"
        ) from None
    except StepFailed as error:
        raise _Problem(f"Postiz: {error}") from None

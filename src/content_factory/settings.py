"""Settings. No other module reads configuration.

Each command loads only the variables it uses:

    settings = load_settings(DATA_DIR)
    settings[DATA_DIR]  # a Path

Values come from the process environment and from `.env` in the current
directory. The process environment wins. A blank value counts as missing.
"""

import os
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

from dotenv import dotenv_values


class SettingsError(Exception):
    """A needed variable is missing or invalid. The message never holds a value."""


class InvalidSetting(SettingsError):
    """A variable that has a value, which cannot be used."""


class Secret:
    """A value that only `get_secret_value()` reveals."""

    def __init__(self, value: str) -> None:
        self._value = value

    def get_secret_value(self) -> str:
        return self._value

    def __repr__(self) -> str:
        return "Secret('**********')"


@dataclass(frozen=True)
class Variable[T]:
    name: str
    # Raises ValueError, saying what is expected, without repeating the value.
    parse: Callable[[str], T]
    default: T | None = None  # used when missing or blank; None: it is needed


def repository_roots() -> list[Path]:
    """The checkout this code runs from and, for a worktree, the main checkout."""
    for root in Path(__file__).resolve().parents:
        dot_git = root / ".git"
        if dot_git.is_dir():
            return [root]
        if dot_git.is_file():
            # A worktree has `gitdir: <main checkout>/.git/worktrees/<name>`.
            line = dot_git.read_text(encoding="utf-8").strip()
            git_dir = (root / line.removeprefix("gitdir: ")).resolve()
            common = git_dir.parent.parent
            if git_dir.parent.name == "worktrees" and common.name == ".git":
                return [root, common.parent]
            return [root]
    return []


def is_within(path: Path, root: Path) -> bool:
    # By file identity: letter case and `\\?\` do not change which folder it is.
    return any(part.exists() and part.samefile(root) for part in (path, *path.parents))


def _data_dir(value: str) -> Path:
    path = Path(value)
    if not path.is_absolute():
        raise ValueError("an absolute path")
    try:
        # Follows `..` and links, so folders are created where the check looked.
        path = path.resolve()
        inside = any(is_within(path, root) for root in repository_roots())
    except (OSError, RuntimeError, ValueError):  # RuntimeError: a symlink loop
        raise ValueError("a path that can be resolved") from None
    if inside:
        raise ValueError("a folder outside the repository")
    return path


def _covers(outer: Path, inner: Path) -> bool:
    # A folder that does not exist yet has no identity to compare by.
    return is_within(inner, outer) if outer.exists() else inner.is_relative_to(outer)


def _backup_dir(value: str) -> Path:
    path = Path(value)
    if not path.is_absolute():
        raise ValueError("an absolute path")
    try:
        path = path.resolve()
        others = repository_roots()
        data_dir = _read_values().get(DATA_DIR.name)
        if data_dir is not None and Path(data_dir).is_absolute():
            others.append(Path(data_dir).resolve())
        overlaps = any(_covers(other, path) or _covers(path, other) for other in others)
    except (OSError, RuntimeError, ValueError):  # RuntimeError: a symlink loop
        raise ValueError("a path that can be resolved") from None
    if overlaps:
        raise ValueError(
            "a folder apart from the repository and DATA_DIR: not one of them, "
            "not inside one and not around one"
        )
    return path


def _source_dir(value: str) -> Path:
    path = Path(value)
    if not path.is_absolute():
        raise ValueError("an absolute path")
    try:
        path = path.resolve()
        exists = path.is_dir()
    except (OSError, RuntimeError, ValueError):  # RuntimeError: a symlink loop
        raise ValueError("a path that can be resolved") from None
    if not exists:
        raise ValueError("an existing folder")
    return path


def _user_id(value: str) -> int:
    digits = value.strip()
    # 19 digits is past anything Telegram uses and what the database holds.
    if not (digits.isascii() and digits.isdigit() and 0 < int(digits) < 10**18):
        raise ValueError("a positive integer")
    return int(digits)


# Long enough that guessing is hopeless without a limit on attempts.
_OWNER_SECRET_LENGTH = 32


def _owner_secret(value: str) -> Secret:
    if len(value) < _OWNER_SECRET_LENGTH:
        raise ValueError(f"at least {_OWNER_SECRET_LENGTH} characters")
    return Secret(value)


def _count(value: str) -> int:
    digits = value.strip()
    if not (digits.isascii() and digits.isdigit()):
        raise ValueError("a non-negative integer")
    return int(digits)


def _hour(value: str) -> int:
    digits = value.strip()
    if not (digits.isascii() and digits.isdigit() and int(digits) <= 23):
        raise ValueError("an hour from 0 to 23")
    return int(digits)


def _on_off(value: str) -> bool:
    word = value.strip()
    if word not in ("on", "off"):
        raise ValueError("on or off")
    return word == "on"


def _positive(value: str) -> int:
    problem = "a positive integer"
    try:
        count = _count(value)
    except ValueError:
        raise ValueError(problem) from None
    if count == 0:
        raise ValueError(problem)
    return count


DATA_DIR = Variable("DATA_DIR", _data_dir)
AI_VIDEOS_DIR = Variable("AI_VIDEOS_DIR", _source_dir)
BACKUP_DIR = Variable("BACKUP_DIR", _backup_dir)  # optional
DATABASE_URL = Variable("DATABASE_URL", Secret)
POSTGRES_PASSWORD = Variable("POSTGRES_PASSWORD", Secret)  # for compose.yaml
ELEVENLABS_MONTHLY_CREDITS = Variable("ELEVENLABS_MONTHLY_CREDITS", _count)
VOICE_MAX_CREDITS_PER_TAKE = Variable("VOICE_MAX_CREDITS_PER_TAKE", _count)
SFX_MAX_CREDITS_PER_EPISODE = Variable("SFX_MAX_CREDITS_PER_EPISODE", _count)
ELEVENLABS_API_KEY = Variable("ELEVENLABS_API_KEY", Secret)
FREESOUND_API_KEY = Variable("FREESOUND_API_KEY", Secret)  # optional
YOUTUBE_API_KEY = Variable("YOUTUBE_API_KEY", Secret)  # optional
TELEGRAM_BOT_TOKEN = Variable("TELEGRAM_BOT_TOKEN", Secret)
TELEGRAM_OWNER_ID = Variable("TELEGRAM_OWNER_ID", _user_id)
POSTIZ_URL = Variable("POSTIZ_URL", str)
POSTIZ_API_KEY = Variable("POSTIZ_API_KEY", Secret)
API_OWNER_SECRET = Variable("API_OWNER_SECRET", _owner_secret)
PUBLISH_HOUR = Variable("PUBLISH_HOUR", _hour, default=18)
MAX_UNPUBLISHED_DRAFTS = Variable("MAX_UNPUBLISHED_DRAFTS", _positive, default=5)
MAX_WAITING_RESEARCHER_IDEAS = Variable(
    "MAX_WAITING_RESEARCHER_IDEAS", _positive, default=5
)
# The most proposed designs of the researcher that wait at once.
MAX_PROPOSED_DESIGNS = Variable("MAX_PROPOSED_DESIGNS", _positive, default=20)
# The design rounds of a design job before the owner is asked how to go on.
DESIGN_MAX_ROUNDS = Variable("DESIGN_MAX_ROUNDS", _positive, default=3)
TREND_ANALYSIS = Variable("TREND_ANALYSIS", _on_off, default=True)
TREND_ANALYSIS_MAX_TURNS = Variable("TREND_ANALYSIS_MAX_TURNS", _positive, default=60)

VARIABLES: tuple[Variable[Any], ...] = (
    DATA_DIR,
    AI_VIDEOS_DIR,
    BACKUP_DIR,
    DATABASE_URL,
    POSTGRES_PASSWORD,
    ELEVENLABS_MONTHLY_CREDITS,
    VOICE_MAX_CREDITS_PER_TAKE,
    SFX_MAX_CREDITS_PER_EPISODE,
    ELEVENLABS_API_KEY,
    FREESOUND_API_KEY,
    YOUTUBE_API_KEY,
    TELEGRAM_BOT_TOKEN,
    TELEGRAM_OWNER_ID,
    POSTIZ_URL,
    POSTIZ_API_KEY,
    API_OWNER_SECRET,
    PUBLISH_HOUR,
    MAX_UNPUBLISHED_DRAFTS,
    TREND_ANALYSIS,
    TREND_ANALYSIS_MAX_TURNS,
    MAX_WAITING_RESEARCHER_IDEAS,
    MAX_PROPOSED_DESIGNS,
    DESIGN_MAX_ROUNDS,
)


class Settings:
    """The variables a command asked for, parsed."""

    def __init__(self, values: dict[str, object]) -> None:
        self._values = values

    def __getitem__[T](self, variable: Variable[T]) -> T:
        return cast(T, self._values[variable.name])

    def __repr__(self) -> str:
        return f"Settings({self._values!r})"


def _read_values() -> dict[str, str]:
    """All values that are not blank, unparsed."""
    try:
        # No interpolation: a `$` in a password or path stays as written.
        # utf-8-sig: Windows editors may start the file with a byte order mark.
        from_file = dotenv_values(".env", interpolate=False, encoding="utf-8-sig")
    except UnicodeDecodeError:
        raise SettingsError(".env is not valid UTF-8") from None
    return {
        name: value
        for source in (from_file, os.environ)
        for name, value in source.items()
        if value and value.strip()
    }


def is_set(variable: Variable[Any]) -> bool:
    """Whether it has a value that is not blank; the value is not checked."""
    return variable.name in _read_values()


def load_settings(*needed: Variable[Any]) -> Settings:
    """Read and validate the needed variables, and no others."""
    values = _read_values()
    missing = [
        variable.name
        for variable in needed
        if variable.name not in values and variable.default is None
    ]
    if missing:
        raise SettingsError(
            f"missing settings: {', '.join(missing)}. "
            "Set them in the environment or in .env; see .env.example."
        )
    parsed: dict[str, object] = {}
    for variable in needed:
        if variable.name not in values:
            parsed[variable.name] = variable.default
            continue
        try:
            parsed[variable.name] = variable.parse(values[variable.name])
        except ValueError as error:
            raise InvalidSetting(f"{variable.name} must be {error}") from None
    return Settings(parsed)

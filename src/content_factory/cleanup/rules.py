"""Which episodes are due for cleanup and which of their files are intermediate."""

import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

from content_factory.backup.rules import is_safe_name
from content_factory.report import FRAME_NAME
from content_factory.storage.records import EpisodeStatus

KEEP_FOR = timedelta(days=7)
RUN_EVERY = timedelta(hours=24)
RETRY_AFTER = timedelta(hours=1)

# The names `pipeline/steps.py` and `production/runner.py` give their renders.
_RENDER = r"(?:(?:silent|final)-[1-9][0-9]*|render-[0-9a-f]{12})"


@dataclass(frozen=True)
class Intermediate:
    """Files to delete: those in `folder` of an episode whose whole name matches."""

    folder: tuple[str, ...]
    name: re.Pattern[str]
    shown: tuple[str, ...]  # as `docs/cleanup.md` lists them


INTERMEDIATE = (
    Intermediate(
        ("out",),
        re.compile(rf"{_RENDER}\.mp4"),
        (
            "out/silent-<run id>.mp4",
            "out/final-<run id>.mp4",
            "out/render-<12 hex>.mp4",
        ),
    ),
    Intermediate(
        ("out", "check"),
        re.compile(r"report\.(?:json|txt)"),
        ("out/check/report.json", "out/check/report.txt"),
    ),
    Intermediate(
        ("out", "check", "frames"),
        FRAME_NAME,
        ("out/check/frames/shot-NN-K.jpg",),
    ),
    Intermediate(
        ("run",),
        re.compile(rf"{_RENDER}\.log"),
        (
            "run/silent-<run id>.log",
            "run/final-<run id>.log",
            "run/render-<12 hex>.log",
        ),
    ),
)


@dataclass(frozen=True)
class Candidate:
    """An episode as the database has it."""

    slug: str
    number: int
    status: EpisodeStatus
    # One per publication: when it was confirmed, or None.
    confirmations: tuple[datetime | None, ...]

    @property
    def episode_id(self) -> str:
        return f"ep-{self.number:02d}"


@dataclass(frozen=True)
class DueEpisode:
    slug: str
    episode_id: str
    confirmed_at: datetime  # the latest confirmation
    reason_to_leave: str | None  # why the database does not say which folder it is


@dataclass(frozen=True)
class FoundFile:
    path: str  # relative to DATA_DIR, with `/`
    size: int


@dataclass(frozen=True)
class FailedFile:
    path: str
    reason: str


def _confirmed_long_enough(candidate: Candidate, now: datetime) -> datetime | None:
    """The latest confirmation of a due episode, or None when it is not due."""
    confirmed = [time for time in candidate.confirmations if time is not None]
    if (
        candidate.status != "published"
        or not confirmed
        or len(confirmed) != len(candidate.confirmations)
    ):
        return None
    latest = max(confirmed)
    return latest if now - latest >= KEEP_FOR else None


def _folder_key(candidate: Candidate) -> tuple[str, str]:
    # Windows takes folder names that differ in case for one folder.
    return candidate.slug.casefold(), candidate.episode_id


def _is_plain_component(slug: str) -> bool:
    return "/" not in slug and is_safe_name(slug)


def due_episodes(candidates: Sequence[Candidate], now: datetime) -> list[DueEpisode]:
    """`candidates` are all episodes, so that two with one folder are noticed."""
    sharing = Counter(_folder_key(each) for each in candidates)
    due = []
    for candidate in candidates:
        confirmed_at = _confirmed_long_enough(candidate, now)
        if confirmed_at is None:
            continue
        reason = None
        if not _is_plain_component(candidate.slug):
            reason = "its serial's slug is not a plain folder name"
        elif sharing[_folder_key(candidate)] > 1:
            reason = "more than one episode in the database leads to its folder"
        due.append(
            DueEpisode(candidate.slug, candidate.episode_id, confirmed_at, reason)
        )
    return due

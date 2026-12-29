"""Wires the `cleanup-preview` command and the daily cleanup of `serve`."""

import threading
from collections.abc import Callable
from datetime import UTC, datetime
from functools import partial
from pathlib import Path

from content_factory.background import BackgroundLoop, checkpoint_of
from content_factory.cleanup.candidates import read_candidates
from content_factory.cleanup.cleaner import Cleaner, Plan
from content_factory.cleanup.episode_folder import DiskEpisodeFolder
from content_factory.cleanup.record import CleanupRecord
from content_factory.cleanup.rules import DueEpisode
from content_factory.cleanup.schedule import ScheduledCleanup
from content_factory.production.episode import EpisodePaths
from content_factory.report import escape
from content_factory.settings import DATA_DIR, DATABASE_URL, load_settings
from content_factory.storage.postgres import open_store
from content_factory.storage.repositories import OpenStore


def _now() -> datetime:
    return datetime.now(UTC)


def _folder(data_dir: Path, episode: DueEpisode) -> DiskEpisodeFolder:
    return DiskEpisodeFolder(EpisodePaths(data_dir, episode.slug, episode.episode_id))


def build_cleaner(
    data_dir: Path,
    open_database: OpenStore,
    clock: Callable[[], datetime],
    checkpoint: Callable[[], None],
) -> Cleaner:
    return Cleaner(
        partial(read_candidates, open_database),
        partial(_folder, data_dir),
        CleanupRecord(data_dir),
        clock,
        checkpoint,
    )


def preview_cleanup() -> None:
    settings = load_settings(DATA_DIR, DATABASE_URL)
    cleaner = build_cleaner(
        settings[DATA_DIR],
        partial(open_store, settings[DATABASE_URL]),
        _now,
        lambda: None,
    )
    _print(cleaner.plan())


def _print(plan: Plan) -> None:
    for planned in plan.episodes:
        episode = planned.episode
        confirmed = episode.confirmed_at.astimezone(UTC)
        print(
            f"{escape(episode.slug)} {episode.episode_id}, "
            f"confirmed {confirmed:%Y-%m-%d %H:%M:%S} UTC"
        )
        for file in planned.files:
            print(f"  {file.path}  {file.size} bytes")
    if plan.left_alone:
        print("Left alone:")
        for left in plan.left_alone:
            episode = left.episode
            print(f"  {escape(episode.slug)} {episode.episode_id}: {left.reason}")
    files = [file for planned in plan.episodes for file in planned.files]
    if not files:
        print("Nothing would be deleted.")
        return
    total = sum(file.size for file in files)
    print(f"Would delete {len(files)} files, {total} bytes in total.")


def daily_cleanup(data_dir: Path, open_database: OpenStore) -> BackgroundLoop:
    """What `serve` runs beside the web server."""
    stop = threading.Event()
    cleaner = build_cleaner(data_dir, open_database, _now, checkpoint_of(stop))
    return BackgroundLoop(ScheduledCleanup(cleaner.clean, _now), stop, "cleanup")

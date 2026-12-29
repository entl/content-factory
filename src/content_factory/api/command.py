"""Wires the `serve` command."""

import logging
import signal
import sys
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from datetime import UTC, datetime
from functools import partial
from pathlib import Path

from content_factory.api.app import build_app
from content_factory.api.server import HOST, bind, serve
from content_factory.api.web_build import WebBuild
from content_factory.api.worker_process import WorkerProcess
from content_factory.backup.command import daily_backup
from content_factory.cleanup.command import daily_cleanup
from content_factory.decisions import DecisionService
from content_factory.pipeline.idea_files import IdeaFiles
from content_factory.pipeline.intake import IdeaIntake
from content_factory.settings import (
    API_OWNER_SECRET,
    DATA_DIR,
    DATABASE_URL,
    ELEVENLABS_MONTHLY_CREDITS,
    is_set,
    load_settings,
)
from content_factory.storage.postgres import open_store

DEFAULT_PORT = 8765

# The command that runs the pipeline worker, and the one place to name it. There
# is none yet: the pipeline's roles and services are not wired together.
WORKER_COMMAND: Sequence[str] | None = None

# Where `npm run build` puts the web UI, in the checkout this runs from.
WEB_DIR = Path(__file__).resolve().parents[3] / "web" / "dist"

# Ctrl+Break and a polite kill stop it as Ctrl+C does.
_ALSO_INTERRUPTS = ("SIGBREAK", "SIGTERM")


def run_serve(port: int) -> None:
    """Serve until Ctrl+C."""
    settings = load_settings(DATA_DIR, DATABASE_URL)
    secret = (
        load_settings(API_OWNER_SECRET)[API_OWNER_SECRET]
        if is_set(API_OWNER_SECRET)
        else None
    )
    monthly_credits = (
        load_settings(ELEVENLABS_MONTHLY_CREDITS)[ELEVENLABS_MONTHLY_CREDITS]
        if is_set(ELEVENLABS_MONTHLY_CREDITS)
        else None
    )
    data_dir = settings[DATA_DIR]
    open_database = partial(open_store, settings[DATABASE_URL])
    with open_database():
        pass  # fails here, not later, if it cannot be reached or is not migrated
    data_dir.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(format="%(asctime)s %(levelname)s %(message)s")
    # Bound before anything starts, so that a taken port starts no worker.
    with bind(port) as listener:
        web = WebBuild(WEB_DIR)
        worker = WorkerProcess(
            WORKER_COMMAND,
            cwd=Path.cwd(),
            output=sys.stderr.buffer,
            on_ended=_say_worker_ended,
        )
        api = build_app(
            open_store=open_database,
            data_dir=data_dir,
            intake=IdeaIntake(open_database, IdeaFiles(data_dir)),
            decisions=DecisionService(open_database, data_dir, []),
            owner_secret=secret,
            port=port,
            worker_state=worker.state,
            clock=partial(datetime.now, UTC),
            web=web,
            monthly_credits=monthly_credits,
        )
        backups = daily_backup(data_dir, settings[DATABASE_URL])
        cleanup = daily_cleanup(data_dir, open_database)
        try:
            with _interrupted_by(_ALSO_INTERRUPTS), worker, backups, cleanup:
                _announce(port, has_secret=secret is not None, has_web=web.is_built())
                serve(api, listener)
        except KeyboardInterrupt:
            pass
    print("Stopped.", flush=True)


def _announce(port: int, *, has_secret: bool, has_web: bool) -> None:
    print(f"Serving on http://{HOST}:{port}. Press Ctrl+C to stop.")
    if not has_web:
        print(
            "The web UI is not built, so only the API answers. To build it, run "
            "`npm ci` and `npm run build` in the repository's root."
        )
    if WORKER_COMMAND is None:
        print(
            "The worker is not running steps: the real roles, voice, rendering and "
            "publishing are not connected yet. Added ideas stay in the inbox."
        )
    else:
        print("The pipeline worker is running.")
    if not has_secret:
        print("API_OWNER_SECRET is not set: ideas and answers will be refused.")
    sys.stdout.flush()


def _say_worker_ended() -> None:
    print(
        "The pipeline worker ended. The API goes on; start serve again to run steps.",
        flush=True,
    )


@contextmanager
def _interrupted_by(names: Sequence[str]) -> Iterator[None]:
    """Each of these signals raises `KeyboardInterrupt`, where the system has it."""
    before = {
        number: signal.signal(number, signal.default_int_handler)
        for number in (getattr(signal, name, None) for name in names)
        if number is not None
    }
    try:
        yield
    finally:
        for number, handler in before.items():
            signal.signal(number, handler)

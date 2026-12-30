"""Wires the `serve` command."""

import logging
import os
import signal
import sys
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from datetime import UTC, datetime
from functools import partial
from pathlib import Path

from content_factory.api.app import build_app
from content_factory.api.child_process import ChildProcess
from content_factory.api.server import HOST, bind, serve
from content_factory.api.views import WorkerState
from content_factory.api.web_build import WebBuild
from content_factory.backup.command import daily_backup, owner_notices
from content_factory.backup.notice_adapters import LoggedNotices
from content_factory.cleanup.command import daily_cleanup
from content_factory.collection.command import daily_collection, no_collection
from content_factory.decisions import DecisionService
from content_factory.pipeline.idea_files import IdeaFiles
from content_factory.pipeline.intake import IdeaIntake
from content_factory.settings import (
    API_OWNER_SECRET,
    DATA_DIR,
    DATABASE_URL,
    ELEVENLABS_MONTHLY_CREDITS,
    TREND_ANALYSIS,
    TREND_ANALYSIS_MAX_TURNS,
    Variable,
    is_set,
    load_settings,
)
from content_factory.startup_check import (
    CheckedSettings,
    CreditLimits,
    check_startup,
)
from content_factory.storage.postgres import open_store

DEFAULT_PORT = 8765

# The child processes, each a command of this program, and the one place to name
# them. -u: their output is not held back. -P: nothing is imported from the
# current folder.
_PROGRAM = (sys.executable, "-u", "-P", "-m", "content_factory")
WORKER_COMMAND: Sequence[str] = (*_PROGRAM, "pipeline-worker")
BOT_COMMAND: Sequence[str] = (*_PROGRAM, "telegram-bot")

# Where `npm run build` puts the web UI, in the checkout this runs from.
WEB_DIR = Path(__file__).resolve().parents[3] / "web" / "dist"

# Ctrl+Break and a polite kill stop it as Ctrl+C does.
_ALSO_INTERRUPTS = ("SIGBREAK", "SIGTERM")


def run_serve(port: int, *, api_only: bool) -> None:
    """Serve until Ctrl+C.

    Unless `api_only`, the pipeline worker and the Telegram bot run beside the
    API, and nothing starts when the startup check fails.
    """
    try:
        with _interrupted_by(_ALSO_INTERRUPTS):
            _serve(port, None if api_only else check_startup())
    except KeyboardInterrupt:
        pass
    print("Stopped.", flush=True)


def _serve(port: int, checked: CheckedSettings | None) -> None:
    """`checked` is None to serve the API only."""
    if checked is None:
        settings = load_settings(DATA_DIR, DATABASE_URL)
        data_dir, address = settings[DATA_DIR], settings[DATABASE_URL]
        secret = _optional(API_OWNER_SECRET)
        monthly_credits = _optional(ELEVENLABS_MONTHLY_CREDITS)
    else:
        data_dir, address = checked.data_dir, checked.database_url
        secret = checked.owner_secret
        monthly_credits = checked.limits.monthly
    # The turn limit is the worker's, but a bad value is refused at every start.
    analysis = load_settings(TREND_ANALYSIS, TREND_ANALYSIS_MAX_TURNS)
    open_database = partial(open_store, address)
    with open_database():
        pass  # fails here, not later, if it cannot be reached or is not migrated
    data_dir.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(format="%(asctime)s %(levelname)s %(message)s")
    # Bound before anything starts, so that a taken port starts no worker.
    with bind(port) as listener:
        web = WebBuild(WEB_DIR)
        environment = dict(os.environ)
        if checked is not None:
            # The environment wins over `.env`, so the limits shown stay in force
            # until `serve` stops.
            environment |= checked.limits.by_setting()
        child = partial(
            ChildProcess,
            cwd=Path.cwd(),
            environment=environment,
            output=sys.stderr.buffer,
        )
        worker = child(
            None if checked is None else WORKER_COMMAND,
            name="pipeline worker",
            on_ended=_say_worker_ended,
        )
        bot = child(
            None if checked is None else BOT_COMMAND,
            name="Telegram bot",
            on_ended=_say_bot_ended,
        )
        # With the API alone there is no worker that could run or have ended.
        worker_state = (
            (lambda: WorkerState.NOT_CONNECTED)
            if checked is None
            else partial(_state_of, worker)
        )
        # Not with the API alone, which makes no request to anything outside.
        collect = no_collection if checked is None else daily_collection
        collection = collect(data_dir)
        api = build_app(
            open_store=open_database,
            data_dir=data_dir,
            intake=IdeaIntake(open_database, IdeaFiles(data_dir)),
            decisions=DecisionService(open_database, data_dir, []),
            owner_secret=secret,
            port=port,
            worker_state=worker_state,
            clock=partial(datetime.now, UTC),
            web=web,
            monthly_credits=monthly_credits,
            scheduled_analysis=analysis[TREND_ANALYSIS],
            collection=collection.status,
        )
        if checked is not None:
            _say_what_is_spent(checked.limits)
        # Telegram is off with the API alone, so nothing is sent there.
        notices = LoggedNotices() if checked is None else owner_notices()
        # The upkeep of the data folder, which runs with the API alone too.
        backups = daily_backup(data_dir, address, notices)
        cleanup = daily_cleanup(data_dir, open_database)
        with worker, bot, backups, cleanup, collection.running:
            _announce(
                port,
                api_only=checked is None,
                has_secret=secret is not None,
                has_web=web.is_built(),
            )
            serve(api, listener)


def _state_of(worker: ChildProcess) -> WorkerState:
    return WorkerState.RUNNING if worker.is_running() else WorkerState.STOPPED


def _optional[T](variable: Variable[T]) -> T | None:
    return load_settings(variable)[variable] if is_set(variable) else None


def _say_what_is_spent(limits: CreditLimits) -> None:
    print(
        "ElevenLabs credits are spent without asking: for every voice take of an "
        "accepted script, and for every sound that has no free match."
    )
    print("The limits in force until serve stops:")
    for name, value in limits.by_setting().items():
        print(f"  {name}={value}")
    sys.stdout.flush()


def _announce(port: int, *, api_only: bool, has_secret: bool, has_web: bool) -> None:
    print(f"Serving on http://{HOST}:{port}. Press Ctrl+C to stop.")
    if not has_web:
        print(
            "The web UI is not built, so only the API answers. To build it, run "
            "`npm ci` and `npm run build` in the repository's root."
        )
    if api_only:
        print(
            "No steps run: --api-only starts no pipeline worker. Telegram is off. "
            "Added ideas stay in the inbox."
        )
    else:
        print("The pipeline worker and the Telegram bot are running.")
    if not has_secret:
        print("API_OWNER_SECRET is not set: ideas and answers will be refused.")
    sys.stdout.flush()


def _say_worker_ended() -> None:
    print(
        "The pipeline worker ended. The rest goes on; start serve again to run steps.",
        flush=True,
    )


def _say_bot_ended() -> None:
    print(
        "The Telegram bot ended. The rest goes on; start serve again to send "
        "decisions to Telegram.",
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

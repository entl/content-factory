"""The `content-factory` command."""

import argparse
import io
import json
import sys
import tempfile
from collections.abc import Sequence
from pathlib import Path

from content_factory.agent_run import RECORDS_FILE, PlanLimit, Success, run_role
from content_factory.analysis.asking import AnalysisPending
from content_factory.analysis.command import request_analysis
from content_factory.api.command import DEFAULT_PORT, run_serve
from content_factory.backup.command import list_backups, run_backup, run_restore
from content_factory.cleanup.command import preview_cleanup
from content_factory.data_dir import create_layout
from content_factory.design_library.command import render_design_stills
from content_factory.errors import (
    BackupError,
    DesignStillsRunning,
    ServeError,
    StartupRefused,
    StorageError,
    TelegramBotError,
    VoiceError,
)
from content_factory.import_design import ImportRefused, import_design
from content_factory.ledger import LEDGER_FILE, LEDGER_FOLDER, Ledger, lock
from content_factory.measure_episode import measure_episode
from content_factory.pipeline.command import run_pipeline_worker
from content_factory.production.console import Console
from content_factory.production.designs import ID_RULE, is_design_id
from content_factory.production.keyboard import TerminalKeyboard
from content_factory.production.preflight import NotReady
from content_factory.production.run_store import RunRefused
from content_factory.settings import (
    AI_VIDEOS_DIR,
    DATA_DIR,
    DATABASE_URL,
    SettingsError,
    load_settings,
)
from content_factory.storage.postgres import migrate, open_store
from content_factory.telegram.command import run_telegram_bot
from content_factory.usage_import import import_requests
from content_factory.video_check import CheckError, check_video
from content_factory.voice import voice


def _design_id(value: str) -> str:
    if not is_design_id(value):
        raise argparse.ArgumentTypeError(ID_RULE)
    return value


def _idea(value: str) -> str:
    if not value.strip():
        raise argparse.ArgumentTypeError("the idea is blank")
    return value


def _port(value: str) -> int:
    if not (value.isascii() and value.isdigit() and 0 < int(value) < 65536):
        raise argparse.ArgumentTypeError("a port is a number from 1 to 65535")
    return int(value)


def _init(args: argparse.Namespace) -> int:
    data_dir = load_settings(DATA_DIR)[DATA_DIR]
    created = create_layout(data_dir)
    print(f"Data folder: {data_dir}")
    print(f"Folders created: {len(created)}" if created else "Nothing to create.")
    return 0


def _check_agent(args: argparse.Namespace) -> int:
    data_dir = load_settings(DATA_DIR)[DATA_DIR]
    with tempfile.TemporaryDirectory(prefix="content-factory-check-") as folder:
        outcome = run_role(
            role="check-agent",
            instructions="You check that the content factory can run an agent role.",
            task="Set `reply` to the word ok.",
            working_folder=Path(folder),
            model="haiku",
            time_limit=120,
            result_schema={
                "type": "object",
                "properties": {"reply": {"type": "string"}},
                "required": ["reply"],
                "additionalProperties": False,
            },
            reads_web=False,
            data_dir=data_dir,
        )
    if isinstance(outcome, Success):
        print(f"Result: {json.dumps(outcome.result)}")
        print(f"Run records: {data_dir / RECORDS_FILE}")
        return 0
    reset = ""
    if isinstance(outcome, PlanLimit):
        if outcome.resets_at is not None:
            reset = f" (resets at {outcome.resets_at.isoformat()})"
        elif outcome.reset_text is not None:
            reset = f" (resets {outcome.reset_text})"
    print(f"error: {outcome.outcome}: {outcome.message}{reset}", file=sys.stderr)
    return 1


def _check_video(args: argparse.Namespace) -> int:
    return 0 if check_video(args.episode) else 1


def _voice(args: argparse.Namespace) -> int:
    result = voice(args.serial, args.episode, args.resend)
    print(f"Output folder: {result.folder}")
    print(f"Credits used: {result.credits}")
    print(f"Rows reused: {result.reused}")
    return 0


def _measure_episode(args: argparse.Namespace) -> int:
    owner = Console(TerminalKeyboard())
    return 0 if measure_episode(args.idea, owner, run_role, check_video) else 1


def _import_design(args: argparse.Namespace) -> int:
    settings = load_settings(DATA_DIR, AI_VIDEOS_DIR)
    report = import_design(
        settings[AI_VIDEOS_DIR], settings[DATA_DIR], args.id, args.force
    )
    print(f"Instructions copied: {report.instructions}")
    print(f"Kit files copied: {report.kit}")
    print(f"Sounds copied: {report.sounds}")
    for label, paths in (
        ("Skipped", report.skipped),
        ("Kept, changed in DATA_DIR", report.kept),
        ("Missing", report.missing),
    ):
        if paths:
            print(f"{label}:")
            for path in paths:
                print(f"  {path}")
    return 0


def _migrate(args: argparse.Namespace) -> int:
    applied = migrate(load_settings(DATABASE_URL)[DATABASE_URL])
    for name in applied:
        print(f"Applied: {name}")
    if not applied:
        print("The database is up to date.")
    return 0


def _telegram_bot(args: argparse.Namespace) -> int:
    run_telegram_bot()
    return 0


def _pipeline_worker(args: argparse.Namespace) -> int:
    run_pipeline_worker()
    return 0


def _serve(args: argparse.Namespace) -> int:
    run_serve(args.port, api_only=args.api_only)
    return 0


def _analyse_trends(args: argparse.Namespace) -> int:
    request_analysis()
    return 0


def _render_design_stills(args: argparse.Namespace) -> int:
    return 0 if render_design_stills() else 1


def _backup(args: argparse.Namespace) -> int:
    run_backup()
    return 0


def _restore(args: argparse.Namespace) -> int:
    if args.list:
        list_backups()
    else:
        run_restore(args.name, overwrite=args.overwrite)
    return 0


def _cleanup_preview(args: argparse.Namespace) -> int:
    preview_cleanup()
    return 0


def _import_voice_usage(args: argparse.Namespace) -> int:
    settings = load_settings(DATABASE_URL, DATA_DIR)
    folder = settings[DATA_DIR] / LEDGER_FOLDER
    path = folder / LEDGER_FILE
    if not path.exists():
        print("Nothing to import: there is no voice usage ledger.")
        return 0
    # Held to the end, so neither `voice` nor a second import runs meanwhile.
    with lock(folder):
        requests = Ledger(path).requests()
        with open_store(settings[DATABASE_URL]) as store:
            report = import_requests(requests, store.usage)
    print(f"Added: {report.added}")
    print(f"Updated: {report.updated}")
    print(f"Unchanged: {report.unchanged}")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    # Redirected output on Windows cannot encode every character of a path or word.
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(errors="backslashreplace")

    parser = argparse.ArgumentParser(prog="content-factory")
    commands = parser.add_subparsers(required=True, metavar="command")
    init = commands.add_parser("init", help="create the folders in DATA_DIR")
    init.set_defaults(run=_init)
    check_agent = commands.add_parser(
        "check-agent", help="run one trivial role through Claude Code"
    )
    check_agent.set_defaults(run=_check_agent)
    voice_command = commands.add_parser(
        "voice", help="make an episode's voice track and word timings"
    )
    voice_command.add_argument("serial", help="the serial's folder name")
    voice_command.add_argument("episode", help="the episode's folder name: ep-NN")
    voice_command.add_argument(
        "--resend",
        action="store_true",
        help="send rows again that may already have been paid for",
    )
    voice_command.set_defaults(run=_voice)
    importer = commands.add_parser(
        "import-design", help="copy a design and the sounds from AI_VIDEOS_DIR"
    )
    importer.add_argument("id", metavar="<id>", type=_design_id, help="design id")
    importer.add_argument(
        "--force", action="store_true", help="overwrite a design changed after import"
    )
    importer.set_defaults(run=_import_design)
    stills = commands.add_parser(
        "render-design-stills", help="make stills for the ready designs without any"
    )
    stills.set_defaults(run=_render_design_stills)
    check = commands.add_parser("check-video", help="check a rendered episode")
    check.add_argument("episode", type=Path, metavar="episode-folder")
    check.set_defaults(run=_check_video)
    measure = commands.add_parser(
        "measure-episode",
        help="make one episode from an idea and report what it used",
    )
    measure.add_argument("idea", type=_idea, help="one line saying what it is about")
    measure.set_defaults(run=_measure_episode)
    migrate_command = commands.add_parser(
        "migrate", help="bring the database at DATABASE_URL up to date"
    )
    migrate_command.set_defaults(run=_migrate)
    usage = commands.add_parser(
        "import-voice-usage", help="copy the voice ledger into the database"
    )
    usage.set_defaults(run=_import_voice_usage)
    telegram = commands.add_parser(
        "telegram-bot", help="send open decisions to Telegram and take the answers"
    )
    telegram.set_defaults(run=_telegram_bot)
    worker = commands.add_parser(
        "pipeline-worker", help="run the pipeline alone; `serve` starts it"
    )
    worker.set_defaults(run=_pipeline_worker)
    serve = commands.add_parser(
        "serve",
        help="run the factory: the API, the pipeline worker and the Telegram bot",
    )
    serve.add_argument(
        "--port", type=_port, default=DEFAULT_PORT, help="default: %(default)s"
    )
    serve.add_argument(
        "--api-only",
        action="store_true",
        help="serve the API and web UI only: no steps run and Telegram is off",
    )
    serve.set_defaults(run=_serve)
    analyse = commands.add_parser(
        "analyse-trends",
        help="ask for a trend analysis, which `serve` runs between two steps",
    )
    analyse.set_defaults(run=_analyse_trends)
    backup = commands.add_parser("backup", help="back up DATA_DIR and the database")
    backup.set_defaults(run=_backup)
    restore = commands.add_parser("restore", help="restore a backup")
    restore.add_argument(
        "--from", dest="name", metavar="<backup name>", help="default: the newest"
    )
    restore.add_argument(
        "--overwrite", action="store_true", help="replace the data that is there"
    )
    restore.add_argument(
        "--list", action="store_true", help="only print the good backups"
    )
    restore.set_defaults(run=_restore)
    preview = commands.add_parser(
        "cleanup-preview",
        help="list what the cleanup of published episodes would delete now",
    )
    preview.set_defaults(run=_cleanup_preview)
    args = parser.parse_args(argv)

    try:
        return int(args.run(args))
    except StartupRefused as refused:
        for problem in refused.problems:
            print(f"error: {problem}", file=sys.stderr)
        return 1
    except (
        AnalysisPending,
        BackupError,
        CheckError,
        DesignStillsRunning,
        ImportRefused,
        NotReady,
        RunRefused,
        ServeError,
        SettingsError,
        StorageError,
        TelegramBotError,
        VoiceError,
    ) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    except OSError as error:
        print(f"error: {error.strerror}: {error.filename}", file=sys.stderr)
        return 1

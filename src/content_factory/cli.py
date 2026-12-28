"""The `content-factory` command."""

import argparse
import io
import json
import re
import sys
import tempfile
from collections.abc import Sequence
from pathlib import Path

from content_factory.agent_run import RECORDS_FILE, PlanLimit, Success, run_role
from content_factory.data_dir import create_layout
from content_factory.errors import VoiceError
from content_factory.import_design import ImportRefused, import_design
from content_factory.measure_episode import measure_episode
from content_factory.production.console import Console
from content_factory.production.preflight import NotReady
from content_factory.production.run_store import RunRefused
from content_factory.settings import (
    AI_VIDEOS_DIR,
    DATA_DIR,
    SettingsError,
    load_settings,
)
from content_factory.video_check import CheckError, check_video
from content_factory.voice import voice


def _design_id(value: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", value):
        raise argparse.ArgumentTypeError(
            "use letters, digits, - and _, starting with a letter or digit"
        )
    return value


def _idea(value: str) -> str:
    if not value.strip():
        raise argparse.ArgumentTypeError("the idea is blank")
    return value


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
    return 0 if measure_episode(args.idea, Console(), run_role, check_video) else 1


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


def main(argv: Sequence[str] | None = None) -> int:
    # Redirected output on Windows cannot encode every character of a path.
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
    check = commands.add_parser("check-video", help="check a rendered episode")
    check.add_argument("episode", type=Path, metavar="episode-folder")
    check.set_defaults(run=_check_video)
    measure = commands.add_parser(
        "measure-episode",
        help="make one episode from an idea and report what it used",
    )
    measure.add_argument("idea", type=_idea, help="one line saying what it is about")
    measure.set_defaults(run=_measure_episode)
    args = parser.parse_args(argv)

    try:
        return int(args.run(args))
    except (
        CheckError,
        ImportRefused,
        NotReady,
        RunRefused,
        SettingsError,
        VoiceError,
    ) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    except OSError as error:
        print(f"error: {error.strerror}: {error.filename}", file=sys.stderr)
        return 1

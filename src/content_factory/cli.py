"""The `content-factory` command."""

import argparse
import io
import sys
from collections.abc import Sequence
from pathlib import Path

from content_factory.data_dir import create_layout
from content_factory.errors import VoiceError
from content_factory.settings import DATA_DIR, SettingsError, load_settings
from content_factory.video_check import CheckError, check_video
from content_factory.voice import voice


def _init(args: argparse.Namespace) -> int:
    data_dir = load_settings(DATA_DIR)[DATA_DIR]
    created = create_layout(data_dir)
    print(f"Data folder: {data_dir}")
    print(f"Folders created: {len(created)}" if created else "Nothing to create.")
    return 0


def _check_video(args: argparse.Namespace) -> int:
    return 0 if check_video(args.episode) else 1


def _voice(args: argparse.Namespace) -> int:
    result = voice(args.serial, args.episode, args.resend)
    print(f"Output folder: {result.folder}")
    print(f"Credits used: {result.credits}")
    print(f"Rows reused: {result.reused}")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    # Redirected output on Windows cannot encode every character of a path.
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(errors="backslashreplace")

    parser = argparse.ArgumentParser(prog="content-factory")
    commands = parser.add_subparsers(required=True, metavar="command")
    init = commands.add_parser("init", help="create the folders in DATA_DIR")
    init.set_defaults(run=_init)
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
    check = commands.add_parser("check-video", help="check a rendered episode")
    check.add_argument("episode", type=Path, metavar="episode-folder")
    check.set_defaults(run=_check_video)
    args = parser.parse_args(argv)

    try:
        return int(args.run(args))
    except (CheckError, SettingsError, VoiceError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    except OSError as error:
        print(f"error: {error.strerror}: {error.filename}", file=sys.stderr)
        return 1

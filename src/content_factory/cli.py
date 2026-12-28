"""The `content-factory` command."""

import argparse
import io
import json
import sys
import tempfile
from collections.abc import Sequence
from pathlib import Path

from content_factory.agent_run import RECORDS_FILE, PlanLimit, Success, run_role
from content_factory.data_dir import create_layout
from content_factory.settings import DATA_DIR, SettingsError, load_settings


def _init() -> int:
    data_dir = load_settings(DATA_DIR)[DATA_DIR]
    created = create_layout(data_dir)
    print(f"Data folder: {data_dir}")
    print(f"Folders created: {len(created)}" if created else "Nothing to create.")
    return 0


def _check_agent() -> int:
    data_dir = load_settings(DATA_DIR)[DATA_DIR]
    with tempfile.TemporaryDirectory(prefix="content-factory-check-") as folder:
        outcome = run_role(
            role="check-agent",
            instructions="You check that the content factory can run an agent role.",
            task="Set `reply` to the word ok.",
            working_folder=Path(folder),
            allowed_tools=(),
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
    args = parser.parse_args(argv)

    try:
        code: int = args.run()
    except SettingsError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    except OSError as error:
        print(f"error: {error.strerror}: {error.filename}", file=sys.stderr)
        return 1
    return code

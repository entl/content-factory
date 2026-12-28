"""Run lint, format check, type check and tests. Changes no source files."""

from collections.abc import Sequence

from _run import argument_parser, run

STEPS = {
    "lint": ["ruff", "check"],
    "format check": ["ruff", "format", "--check"],
    "type check": ["mypy"],
    "tests": ["pytest"],
}


def main(argv: Sequence[str] | None = None) -> int:
    argument_parser(__doc__).parse_args(argv)
    failed = []
    for name, command in STEPS.items():
        # Flushed so that redirected output keeps the label above the tool's.
        print(f"==> {name}", flush=True)
        if run(*command) != 0:
            failed.append(name)
    print(f"Failed: {', '.join(failed)}" if failed else "All checks passed.")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())

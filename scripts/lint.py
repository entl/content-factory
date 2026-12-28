"""Lint with Ruff."""

from collections.abc import Sequence

from _run import argument_parser, run


def main(argv: Sequence[str] | None = None) -> int:
    parser = argument_parser(__doc__)
    parser.add_argument("--fix", action="store_true", help="apply Ruff's safe fixes")
    args = parser.parse_args(argv)
    return run("ruff", "check", *(["--fix"] if args.fix else []))


if __name__ == "__main__":
    raise SystemExit(main())

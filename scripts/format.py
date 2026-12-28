"""Format with Ruff. Rewrites files unless --check is given."""

from collections.abc import Sequence

from _run import argument_parser, run


def main(argv: Sequence[str] | None = None) -> int:
    parser = argument_parser(__doc__)
    parser.add_argument("--check", action="store_true", help="report only")
    args = parser.parse_args(argv)
    return run("ruff", "format", *(["--check"] if args.check else []))


if __name__ == "__main__":
    raise SystemExit(main())

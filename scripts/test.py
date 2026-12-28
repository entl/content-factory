"""Run the tests with pytest."""

from collections.abc import Sequence

from _run import argument_parser, run


def main(argv: Sequence[str] | None = None) -> int:
    argument_parser(__doc__).parse_args(argv)
    return run("pytest")


if __name__ == "__main__":
    raise SystemExit(main())

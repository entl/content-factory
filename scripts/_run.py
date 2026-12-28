"""What the helpers in this folder share."""

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def argument_parser(description: str | None) -> argparse.ArgumentParser:
    return argparse.ArgumentParser(description=description, allow_abbrev=False)


def run(*command: str) -> int:
    """Run `python -m <command>` in the repo root and return its exit code."""
    result = subprocess.run([sys.executable, "-m", *command], cwd=ROOT, check=False)
    return result.returncode
